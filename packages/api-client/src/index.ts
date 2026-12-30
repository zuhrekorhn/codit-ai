import createClient, { type ClientOptions } from "openapi-fetch";

import type { components as AccountComponents, paths as AccountPaths } from "./generated/account";
import type { components as BillingComponents, paths as BillingPaths } from "./generated/billing";
import type { components as ChatComponents, paths as ChatPaths } from "./generated/chat";
import type {
  components as MediaJobsComponents,
  paths as MediaJobsPaths,
} from "./generated/media-jobs";
import type { components as ModelComponents, paths as ModelPaths } from "./generated/model";
import type { components as UsageComponents, paths as UsagePaths } from "./generated/usage";

// /internal/ uçlarını çıkarır. Onları yalnızca servisler birbirine karşı kullanır,
// gateway de dışarıya açmaz.
type Public<Paths> = {
  [Path in keyof Paths as Path extends `/internal/${string}` ? never : Path]: Paths[Path];
};

type PublicPaths = Public<AccountPaths> &
  Public<BillingPaths> &
  Public<ChatPaths> &
  Public<MediaJobsPaths> &
  Public<ModelPaths> &
  Public<UsagePaths>;

// Bütün servisler tek gateway'in arkasında olduğu için tek istemci yeter.
// Sunucunun döndüğü hata fırlatılmaz, cevaptaki error alanında gelir. Sunucuya hiç
// ulaşılamazsa fetch'in hatası fırlatılır.
export function createApiClient(options: ClientOptions) {
  return createClient<PublicPaths>(options);
}

export { creditsOf, millicreditsOf } from "./credits";

// Arayüzün adıyla kullandığı account ve chat türleri.
type AccountSchemas = AccountComponents["schemas"];
export type ConsentType = AccountSchemas["ConsentType"];
export type AdminAccount = AccountSchemas["AdminAccount"];
export type AdminUser = AccountSchemas["AdminUser"];
export type AdminUserBlock = AccountSchemas["AdminUserBlock"];
export type AdminUserDetail = AccountSchemas["AdminUserDetail"];
export type SignupSettings = AccountSchemas["SignupSettings"];
export type TrialSettings = AccountSchemas["TrialSettings"];
type BillingSchemas = BillingComponents["schemas"];
export type CreditsPerUsd = BillingSchemas["CreditsPerUsd"];
export type WelcomeCredit = BillingSchemas["WelcomeCredit"];
export type Plan = BillingSchemas["Plan"];
export type NewPlan = BillingSchemas["NewPlan"];
export type CreditPack = BillingSchemas["CreditPack"];
export type SpendingLimits = BillingSchemas["SpendingLimits"];
export type SpendingLimit = BillingSchemas["SpendingLimit"];
export type CreditBalance = BillingSchemas["CreditBalance"];
export type CreditEntry = BillingSchemas["CreditEntry"];
type ChatSchemas = ChatComponents["schemas"];
export type ConversationContext = ChatSchemas["ConversationContext"];
export type Conversation = ChatSchemas["Conversation"];
export type Message = ChatSchemas["Message"];
export type FoundMessage = ChatSchemas["FoundMessage"];
export type Rating = ChatSchemas["Rating"];
export type ReportReason = ChatSchemas["ReportReason"];
export type AdminReport = ChatSchemas["AdminReport"];
export type ReportCount = ChatSchemas["ReportCount"];
export type ChatLimits = ChatSchemas["ChatLimits"];
export type FinishReason = ChatSchemas["StreamDone"]["finish_reason"];
export type StreamMeta = ChatSchemas["StreamMeta"];
export type StreamDelta = ChatSchemas["StreamDelta"];
export type StreamSearch = ChatSchemas["StreamSearch"];
export type StreamDone = ChatSchemas["StreamDone"];
export type StreamError = ChatSchemas["StreamError"];
export type WebSource = ChatSchemas["WebSource"];
export type ImageRequest = ChatSchemas["ImageRequest"];
export type MessageFile = ChatSchemas["MessageFile"];

// Sitenin görsel oluştururken kullandığı türler.
type MediaJobsSchemas = MediaJobsComponents["schemas"];
export type MediaEstimate = MediaJobsSchemas["MediaEstimate"];
export type UploadSettings = MediaJobsSchemas["UploadSettings"];
export type ImageOptions = MediaEstimate["options"];

// Sitenin ve yönetim panelinin kullandığı model türleri.
type ModelSchemas = ModelComponents["schemas"];
export type ModelSummary = ModelSchemas["ModelSummary"];
export type AdminModel = ModelSchemas["AdminModel"];
export type KnownModel = ModelSchemas["KnownModel"];
export type ProviderConnection = ModelSchemas["ProviderConnection"];
export type SavedProviderKey = ModelSchemas["SavedProviderKey"];
export type Problem = ModelSchemas["Problem"];
export type PriceAmounts = ModelSchemas["PriceAmounts"];
export type PriceChange = ModelSchemas["PriceChange"];
export type TryResult = ModelSchemas["TryResult"];
export type Price = ModelSchemas["Price"];
export type ModerationTopic = ModelSchemas["ModerationTopic"];
export type ModerationBlock = ModelSchemas["ModerationBlock"];
export type RoutingRule = ModelSchemas["RoutingRule"];
export type SystemPrompt = ModelSchemas["SystemPrompt"];
export type EvalRun = ModelSchemas["EvalRun"];
export type EvalAnswer = ModelSchemas["EvalAnswer"];
export type EvalBudget = ModelSchemas["EvalBudget"];
export type EvalReading = ModelSchemas["EvalReading"];
export type EvalReadingItem = ModelSchemas["EvalReadingItem"];
export type EvalDecision = ModelSchemas["EvalDecision"];
export type EvalComparison = ModelSchemas["EvalComparison"];
export type EvalSet = ModelSchemas["EvalSet"];
export type EvalEstimate = ModelSchemas["EvalEstimate"];
// Sözleşme before ve after'ın alanlarını saymıyor. Üretici böyle bir nesneyi hep boş sanıyor.
type AuditValues = Record<string, unknown> | null;
export type AuditLog = Omit<ModelSchemas["AuditLog"], "before" | "after"> & {
  before: AuditValues;
  after: AuditValues;
};

// Yönetim panelinin kullandığı harcama türleri.
type UsageSchemas = UsageComponents["schemas"];
export type UsageSummary = UsageSchemas["UsageSummary"];
export type UsageTotals = UsageSchemas["UsageTotals"];
export type UsageDay = UsageSchemas["UsageDay"];
export type ModelUsage = UsageSchemas["ModelUsage"];
export type UsageRequest = UsageSchemas["UsageRequest"];
export type UsagePerformance = UsageSchemas["UsagePerformance"];
export type Speed = UsageSchemas["Speed"];
export type WorkspaceUsage = UsageSchemas["WorkspaceUsage"];
export type TrialUsage = UsageSchemas["TrialUsage"];
export type KeyUsage = UsageSchemas["KeyUsage"];
export type UsageCounts = UsageSchemas["UsageCounts"];
export type SystemHealth = UsageSchemas["SystemHealth"];
export type HealthStatus = UsageSchemas["HealthStatus"];
export type ServiceHealth = UsageSchemas["ServiceHealth"];
export type DependencyHealth = UsageSchemas["DependencyHealth"];
export type QueueHealth = UsageSchemas["QueueHealth"];
