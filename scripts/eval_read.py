"""Açık uçlu cevapları model adını göstermeden yan yana okutan yerel sayfa (#313).

Önce scripts/eval_run.py iki sınavı da bitirir. Sonra repo kökünden, pahalı olan ikinci:
    uv run python scripts/eval_read.py gpt-6-luna_none gpt-6-luna_low

Sayfa http://127.0.0.1:8765 adresinde açılır, yalnızca bu bilgisayardan görülür. Her karar
hemen eval-results/<set>/readings.json dosyasına yazılır. Ctrl+C ile kapatılıp sonra kaldığı
yerden sürdürülebilir. Betiğin karar veremediği bilgi soruları da aynı sayfada sorulur.
"""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from eval_run import RESULTS, load_questions
from eval_score import Readings, load_answers, load_readings, second_is_left
from model_service.domain.eval_scoring import score

PORT = 8765
PAGE = Path(__file__).with_name("eval_read.html")
DECISIONS = {"pair": {"left", "right", "equal"}, "fact": {"correct", "wrong", "unknown"}}

Pair = tuple[str, str]


def reading_items(
    pair: Pair,
    questions: Sequence[Mapping[str, Any]],
    answers: Sequence[Mapping[str, Mapping[str, Any]]],
    readings: Readings,
) -> list[dict[str, Any]]:
    """Karar bekleyen sorular. Sınav adı sayfaya gitmez, yoksa cevabın kimin olduğu görünür."""
    decided = readings.pairs.get("__".join(pair), {})
    items: list[dict[str, Any]] = []
    for question in questions:
        number = question["id"]
        both = all(number in given for given in answers)
        if question["scoring"] == "blind" and both and number not in decided:
            first, second = (given[number]["answer"] for given in answers)
            left, right = (second, first) if second_is_left(pair, number) else (first, second)
            shown = {"prompt": question["prompt"], "left": left, "right": right}
            items.append({"kind": "pair", "id": number, **shown})
    by_id = {question["id"]: question for question in questions}
    for index, run in enumerate(pair):
        waiting = score(questions, answers[index], readings.facts.get(run, {})).review
        for number in sorted(waiting):
            items.append(
                {
                    "kind": "fact",
                    "id": f"{index}:{number}",
                    "prompt": by_id[number]["prompt"],
                    "expected": " / ".join(by_id[number]["answers"]),
                    "left": answers[index][number]["answer"],
                }
            )
    return items


def save_decision(path: Path, pair: Pair, body: Mapping[str, str]) -> None:
    kind, number, decision = body["kind"], body["id"], body["decision"]
    if decision not in DECISIONS.get(kind, set()):
        raise ValueError(f"Tanınmayan karar: {kind} {decision}")
    readings = load_readings(path)
    if kind == "pair":
        readings.pairs.setdefault("__".join(pair), {})[number] = decision
    else:
        index, _, question_id = number.partition(":")
        readings.facts.setdefault(pair[int(index)], {})[question_id] = decision
    data = {"pairs": readings.pairs, "facts": readings.facts}
    # Yazarken elektrik giderse eski kararlar kaybolmasın: önce yeni dosya, sonra yer değiştirme.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def make_handler(folder: Path, pair: Pair, set_name: str) -> type[BaseHTTPRequestHandler]:
    questions = load_questions(set_name)
    answers = [load_answers(folder, run) for run in pair]
    path = folder / "readings.json"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/items":
                items = reading_items(pair, questions, answers, load_readings(path))
                self._reply(200, "application/json", json.dumps(items).encode())
            else:
                self._reply(200, "text/html; charset=utf-8", PAGE.read_bytes())

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                save_decision(path, pair, json.loads(body))
            except (ValueError, KeyError, IndexError):
                self._reply(400, "text/plain", b"")
            else:
                self._reply(204, "text/plain", b"")

        def _reply(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            """Her istek için ekrana satır yazılmaz."""

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Cevapları model adı görünmeden okutur")
    parser.add_argument("runs", nargs=2, help="iki sınav, pahalı olan ikinci")
    parser.add_argument("--set", default="tr-general-v1")
    args = parser.parse_args()
    pair = (args.runs[0], args.runs[1])
    handler = make_handler(RESULTS / args.set, pair, args.set)
    server = HTTPServer(("127.0.0.1", PORT), handler)
    sys.stdout.write(f"http://127.0.0.1:{PORT} adresini aç. Kapatmak için Ctrl+C.\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
