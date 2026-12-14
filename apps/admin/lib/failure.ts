// Yapılamayan bir işlemin ekranda yazılacak nedeni. signedOut doğruysa giriş bağlantısı da çıkar.
export type Failure = { text: string; signedOut: boolean };
