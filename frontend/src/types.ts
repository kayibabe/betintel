export interface Health {
  status: string;
  app: string;
  environment: string;
  demo_mode: boolean;
  api_configured: boolean;
  scheduler_enabled: boolean;
  timezone: string;
  today: string;
}

export interface Performance {
  total: number;
  won: number;
  lost: number;
  void: number;
  pending: number;
  hit_rate: number | null;
  staked: number;
  net_profit: number;
  roi: number | null;
  avg_odds: number | null;
  max_drawdown: number;
  bands?: Record<string, Performance>;
  by_market?: Record<string, Performance>;
}

export interface TicketSummary {
  id: number;
  band: string;
  band_label: string;
  combined_odds: number;
  probability: number;
  expected_value: number;
  status: string;
}

export interface Summary {
  date: string;
  selections: number;
  tiers: Record<string, number>;
  qualified: number;
  no_bet: boolean;
  tickets: TicketSummary[];
  ticket_performance: Performance;
  selection_performance: Performance;
}

export interface Fixture {
  id: number;
  api_id: number | null;
  kickoff: string | null;
  status: string;
  league: string;
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
}

export interface Selection {
  id: number;
  fixture_id: number;
  kickoff: string | null;
  league: string;
  home: string;
  away: string;
  market: string;
  market_label: string;
  raw_probability: number;
  calibrated_probability: number;
  bookmaker_odds: number;
  fair_odds: number;
  implied_probability: number;
  edge: number;
  expected_value: number;
  tier: "A" | "B" | "C" | "UNQUALIFIED";
  status: string;
  historical_hit_rate: number | null;
  historical_roi: number | null;
  historical_sample: number;
  reliability: number;
  data_quality: number;
  result: string | null;
  date: string;
}

export interface TicketLeg {
  id: number;
  fixture: string;
  market: string;
  market_label: string;
  price: number;
  probability: number;
  kickoff: string | null;
  result: string | null;
}

export interface Ticket {
  id: number;
  date: string;
  band: string;
  band_label: string;
  combined_odds: number;
  probability: number;
  expected_value: number;
  stake: number;
  status: string;
  return_amount: number | null;
  profit: number | null;
  legs_count: number;
  notes: string | null;
  settled_at: string | null;
  legs: TicketLeg[];
}

export interface Band {
  band: string;
  label: string;
  min_odds: number;
  max_odds: number | null;
  ticket: Ticket | null;
}

export interface AccumulatorDay {
  date: string;
  bands: Band[];
  no_bet: boolean;
}

export interface CalibrationReport {
  market: string;
  raw: { brier: number; log_loss: number; ece: number; sample: number };
  calibrated: { brier: number; log_loss: number; ece: number; sample: number };
  curve: { bin: string; predicted: number; observed: number; count: number }[];
  raw_curve: { bin: string; predicted: number; observed: number; count: number }[];
}

export interface ModelRow {
  model: string;
  status: string;
  brier: number | null;
  log_loss: number | null;
  ece?: number | null;
  hit_rate?: number | null;
  roi: number | null;
  sample: number;
  market?: string;
}

export interface PerformanceResponse {
  tickets: Performance;
  selections: Performance;
  equity: { date: string | null; cumulative_profit: number }[];
  equity_by_band: Record<string, { date: string | null; cumulative_profit: number }[]>;
}

export interface SettingsResponse {
  values: Record<string, number>;
  environment: Record<string, string | number | boolean>;
}
