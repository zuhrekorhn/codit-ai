// Sorgusu boşsa sonunda "?" kalmayan adres.
export function addressOf(path: string, params: Record<string, string>) {
  const query = new URLSearchParams(params).toString();
  return query ? `${path}?${query}` : path;
}
