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

export interface CustomCommand { name: string; body: string; desc: string; }

export interface Task { id: number; text: string; status: "pending" | "in_progress" | "done"; }

export type UiItem =
  | { kind: "user"; text: string; checkpoint?: string }
  | { kind: "assistant"; text: string }
  | { kind: "thinking"; text: string }
  | { kind: "tool"; id: string; name: string; input: any; status: "running" | "ok" | "err"; output?: string }
  | { kind: "note"; text: string }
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
  commands: CustomCommand[];
  agents: string[];
  skills: { name: string; desc: string }[];
  fast_model: string;
  fast_auto: boolean;
  budget_usd: number;
  tasks: Task[];
}

export type ServerEvent =
  | ({ type: "ready" } & ReadyLike)
  | ({ type: "resumed" } & ReadyLike)
  | ({ type: "rewound" } & ReadyLike)
  | { type: "assistant_delta"; text: string }
  | { type: "thinking_delta"; text: string }
  | { type: "tasks"; tasks: Task[] }
  | { type: "compare_delta"; slot: number; text: string }
  | { type: "compare_done"; slot: number }
  | { type: "checkpoint"; id: string; label: string }
  | { type: "tool_start"; id: string; name: string; input: any }
  | { type: "tool_end"; id: string; name: string; ok: boolean; output: string }
  | { type: "permission_request"; id: string; tool: string; input: any; preview: Preview }
  | { type: "usage"; input_tokens: number; output_tokens: number; context_tokens: number; cost_usd: number }
  | { type: "turn_done"; context_tokens: number }
  | { type: "model_changed"; model: string }
  | { type: "mode_changed"; mode: string }
  | { type: "cwd_changed"; cwd: string }
  | { type: "context_breakdown"; parts: Record<string, number> }
  | { type: "compacting" }
  | { type: "compacted"; context_tokens: number }
  | { type: "fast_model_changed"; model: string; auto: boolean }
  | { type: "budget_changed"; budget_usd: number }
  | { type: "budget_exceeded"; cost_usd: number; budget_usd: number }
  | { type: "note"; text: string }
  | { type: "interrupted" }
  | { type: "error"; message: string };
