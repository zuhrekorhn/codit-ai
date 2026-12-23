// Yazılan mesaja eklenen görseller. Seçilen görsel hemen yüklenir, mesajla yalnızca kimliği gider.
import { browserClient } from "@codit/api-client/browser";
import { useEffect, useRef, useState } from "react";

import { fileUrl } from "./files";
import { ImageError, shrinkImage } from "./shrink-image";

// Bir mesaja en fazla bu kadar görsel eklenir (contracts/openapi/chat.yaml, MemberContent).
export const MAX_IMAGES = 5;
const UPLOAD_TIMEOUT_MS = 60_000;

export type Attachment = {
  key: string;
  // Önizlemenin adresi.
  url: string;
  // Yüklenince belli olur.
  fileId?: string;
  errorCode?: string;
};

export function useAttachments(workspaceId: string | null) {
  const [items, setItems] = useState<Attachment[]>([]);
  // Seçilenlerin bir bölümü sığmadı.
  const [isOverLimit, setIsOverLimit] = useState(false);
  // Süren yüklemeler. Kaldırılan görselin yüklemesi durdurulur.
  const uploads = useRef(new Map<string, AbortController>());

  useEffect(() => {
    const running = uploads.current;
    return () => running.forEach((upload) => upload.abort());
  }, []);

  async function upload(key: string, file: Blob) {
    const controller = new AbortController();
    uploads.current.set(key, controller);
    const result = await uploadImage(workspaceId!, file, controller.signal);
    uploads.current.delete(key);
    setItems((now) => now.map((item) => (item.key === key ? { ...item, ...result } : item)));
  }

  function add(files: File[]) {
    if (!workspaceId) return;
    const accepted = files.slice(0, MAX_IMAGES - items.length);
    setIsOverLimit(accepted.length < files.length);
    const added = accepted.map((file) => ({
      file,
      key: crypto.randomUUID(),
      url: URL.createObjectURL(file),
    }));
    setItems((now) => [...now, ...added.map(({ key, url }) => ({ key, url }))]);
    for (const { key, file } of added) void upload(key, file);
  }

  function remove(key: string) {
    uploads.current.get(key)?.abort();
    items.filter((item) => item.key === key).forEach(release);
    setItems((now) => now.filter((item) => item.key !== key));
    setIsOverLimit(false);
  }

  function clear() {
    items.forEach(release);
    setItems([]);
    setIsOverLimit(false);
  }

  // Gönderilemeyen mesajın görselleri kutuya döner. Bu arada eklenenler de durur.
  function restore(fileIds: string[]) {
    if (!workspaceId) return;
    const returned = fileIds.map((id) => ({ key: id, url: fileUrl(workspaceId, id), fileId: id }));
    setItems((now) => [...returned, ...now].slice(0, MAX_IMAGES));
  }

  return {
    items,
    isOverLimit,
    isUploading: items.some((item) => !item.fileId && !item.errorCode),
    hasFailed: items.some((item) => item.errorCode),
    fileIds: items.flatMap(({ fileId }) => fileId ?? []),
    add,
    remove,
    clear,
    restore,
  };
}

function release({ url }: Attachment) {
  if (url.startsWith("blob:")) URL.revokeObjectURL(url);
}

async function uploadImage(
  workspaceId: string,
  file: Blob,
  signal: AbortSignal,
): Promise<{ fileId: string } | { errorCode: string }> {
  try {
    const image = await shrinkImage(file);
    const { data, error } = await browserClient().POST("/v1/workspaces/{workspace_id}/files", {
      params: { path: { workspace_id: workspaceId } },
      headers: { "content-type": image.type },
      // Üretilen tür gövdeyi yazı sanıyor, oysa gövde dosyanın kendisi.
      body: image as unknown as string,
      bodySerializer: (body) => body,
      signal: AbortSignal.any([signal, AbortSignal.timeout(UPLOAD_TIMEOUT_MS)]),
    });
    if (data) return { fileId: data.file_id };
    return { errorCode: (error as { code?: string }).code ?? "unknown" };
  } catch (error) {
    return { errorCode: error instanceof ImageError ? error.message : "unreachable" };
  }
}
