// Testlerde chat'in akan cevabı. Biçimi contracts/openapi/chat.yaml'daki örnekle aynı.
export const META = {
  conversation_id: "c1",
  user_message_id: "s1",
  message_id: "m1",
  seq: 1,
  variant: 1,
  model_id: "model",
};

export function sse(name: "meta" | "delta" | "search" | "done" | "error", data: object) {
  return `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
}
