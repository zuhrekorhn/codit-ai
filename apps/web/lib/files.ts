// Görseller kendi sitemizin adresinden, oturum çereziyle okunur (ADR 0015).
export function fileUrl(workspaceId: string, fileId: string) {
  return `/api/v1/workspaces/${workspaceId}/files/${fileId}/content`;
}
