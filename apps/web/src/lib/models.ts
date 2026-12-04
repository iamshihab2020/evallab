// Groq model IDs offered in the UI. Keep in step with DEFAULT_MODEL in
// apps/api/src/config.py.
//
// Groq shut down llama-3.3-70b-versatile on 2026-08-16. Only Production models
// belong here: Groq says Preview models "may be discontinued at short notice".
export const DEFAULT_MODEL = "openai/gpt-oss-120b";

export const AGENT_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"];

// The judge must emit JSON inside a 320-token budget. Both pass at the low
// reasoning effort llm.py sends for these models.
export const JUDGE_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"];

/** "openai/gpt-oss-120b" -> "gpt-oss-120b": the provider prefix adds nothing on screen. */
export function modelName(id: string): string {
  return id.slice(id.lastIndexOf("/") + 1);
}
