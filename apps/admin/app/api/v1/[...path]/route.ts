// Panelin ekranlarının servislere ulaştığı kapı. İşi packages/bff yapar.
export {
  apiRoute as DELETE,
  apiRoute as GET,
  apiRoute as PATCH,
  apiRoute as POST,
  apiRoute as PUT,
} from "@/lib/bff";
