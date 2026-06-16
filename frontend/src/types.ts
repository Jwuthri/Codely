export interface ModelInfo {
  id: string;
  provider: string;
  label: string;
  context: number;
  available: boolean;
  price_in?: number;
  price_out?: number;
}

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  context_tokens: number;
  cost_usd: number;
}

export interface SessionMeta {
  id: string;
  title: string;
  model: string;
  cwd: string;
  updated_at: number;
  messages: number;
}

export type Preview =
  | { kind: "diff"; path: string; diff: string }
  | { kind: "command"; command: string }
  | Record<string, never>;

export type UiItem =
  | { kind: "user"; text: string; checkpoint?: string }
  | { kind: "assistant"; text: string }
  | { kind: "tool"; id: string; name: string; input: any; status: "running" | "ok" | "err"; output?: string }
  | { kind: "error"; text: string };

interface ReadyLike {
  session: string;
  model: string;
  mode: string;
  modes: string[];
  models: ModelInfo[];
  cwd: string;
  title: string;
  transcript: UiItem[];
  usage: Usage;
}

export type ServerEvent =
  | ({ type: "ready" } & ReadyLike)
  | ({ type: "resumed" } & ReadyLike)
  | ({ type: "rewound" } & ReadyLike)
  | { type: "assistant_delta"; text: string }
  | { type: "checkpoint"; id: string; label: string }
  | { type: "tool_start"; id: string; name: string; input: any }
  | { type: "tool_end"; id: string; name: string; ok: boolean; output: string }
  | { type: "permission_request"; id: string; tool: string; input: any; preview: Preview }
  | { type: "usage"; input_tokens: number; output_tokens: number; context_tokens: number; cost_usd: number }
  | { type: "turn_done"; context_tokens: number }
  | { type: "model_changed"; model: string }
  | { type: "mode_changed"; mode: string }
  | { type: "cwd_changed"; cwd: string }
  | { type: "interrupted" }
  | { type: "error"; message: string };
