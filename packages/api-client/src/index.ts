import createClient, { type ClientOptions } from "openapi-fetch";

import type { paths as AccountPaths } from "./generated/account";
import type { paths as ChatPaths } from "./generated/chat";
import type { paths as ModelPaths } from "./generated/model";

// /internal/ uçlarını çıkarır. Onları yalnızca servisler birbirine karşı kullanır,
// gateway de dışarıya açmaz.
type Public<Paths> = {
  [Path in keyof Paths as Path extends `/internal/${string}` ? never : Path]: Paths[Path];
};

type PublicPaths = Public<AccountPaths> & Public<ChatPaths> & Public<ModelPaths>;

// Bütün servisler tek gateway'in arkasında olduğu için tek istemci yeter.
// Sunucunun döndüğü hata fırlatılmaz, cevaptaki error alanında gelir. Sunucuya hiç
// ulaşılamazsa fetch'in hatası fırlatılır.
export function createApiClient(options: ClientOptions) {
  return createClient<PublicPaths>(options);
}
