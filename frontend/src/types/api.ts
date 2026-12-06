export type CommodityCategory =
  | "Vegetables"
  | "Fruits"
  | "Grains/Millets"
  | "Pulses"
  | "Spices"
  | "Oilseeds"
  | "Plantation/Flowers"
  | "Other";

export type BuyerType = "APMC" | "ENAM" | "ONDC_SELLER_APP" | "LOCAL_VENDOR";
export type CropGrade = "A" | "B" | "C";
export type SellMode = "SINGLE" | "DISTRIBUTED";
export type SellEventStatus =
  | "OPEN"
  | "FROZEN"
  | "PARTIALLY_FILLED_EXPIRED"
  | "FILLED"
  | "EXPIRED"
  | "CANCELLED";
export type BuyQuoteStatus =
  | "PENDING"
  | "ACCEPTED"
  | "REJECTED_EXPIRED"
  | "SKIPPED_INSUFFICIENT_LOT";
export type OrderStatus =
  | "ACCEPTED"
  | "RENEGOTIATED_CONFIRMED"
  | "CONFIRMED"
  | "CANCELLED";

export type AppRole = "farmer" | "buyer" | "dashboard";

export interface Commodity {
  id: number;
  name: string;
  category: CommodityCategory;
  ondc_code: string | null;
  default_unit: string;
  is_active: boolean;
}

export interface CommodityListResponse {
  total: number;
  items: Commodity[];
}

export interface PincodeInfo {
  pincode: string;
  office_name: string;
  district: string;
  latitude: number;
  longitude: number;
}

export interface NearbyBuyer {
  buyer_id: number;
  name: string;
  buyer_type: BuyerType;
  market_id: string | null;
  pincode: string | null;
  district: string;
  latitude: number;
  longitude: number;
  distance_km: number;
}

export interface NearbyBuyersResponse {
  pincode: string;
  office_name: string;
  district: string;
  latitude: number;
  longitude: number;
  apmc_enam_buyers: NearbyBuyer[];
  local_ondc_buyers: NearbyBuyer[];
  radius_fallback_applied: boolean;
}

export interface SellEvent {
  event_id: string;
  root_event_id: string;
  parent_event_id: string | null;
  commodity_id: number;
  grade: CropGrade;
  sell_mode: SellMode;
  allow_split: boolean;
  original_qty_kg: string;
  remaining_qty_kg: string;
  pincode: string;
  status: SellEventStatus;
  version: number;
  max_radius_km: number | null;
  max_buyers: number | null;
  notes: string | null;
  freeze_at: string;
  expires_at: string;
  created_at: string;
}

export interface SellEventListItem {
  event_id: string;
  root_event_id: string;
  parent_event_id: string | null;
  commodity_id: number;
  commodity_name: string;
  category: CommodityCategory;
  grade: CropGrade;
  sell_mode: SellMode;
  quantity_kg: string;
  original_qty_kg: string;
  remaining_qty_kg: string;
  pincode: string;
  district: string;
  status: SellEventStatus;
  quote_count: number;
  allow_split: boolean;
  notes: string | null;
  freeze_at: string;
  expires_at: string;
  created_at: string;
}

export interface SellEventCreatePayload {
  commodity_id: number;
  grade: CropGrade;
  quantity_kg: number;
  pincode: string;
  sell_mode?: SellMode;
  allow_split?: boolean;
  max_radius_km?: number;
  max_buyers?: number;
  notes?: string;
}

export interface SellEventPublishResponse {
  event: SellEvent;
  matched_buyers: NearbyBuyer[];
  radius_fallback_applied: boolean;
}

export interface DailyBenchmarkPoint {
  trade_date: string;
  modal_price_per_kg: string;
}

export interface ApmcBenchmark {
  apmc_market_id: string | null;
  apmc_name: string | null;
  last_7_days: DailyBenchmarkPoint[];
  latest_modal_price_per_kg: string | null;
  yod_change_pct: string | null;
  trend_direction: "UP" | "DOWN" | "FLAT";
  grade_segregation_available: boolean;
  disclaimer: string;
}

export interface LogisticsBreakdown {
  distance_km: number;
  handling_cost_inr: string;
  transport_cost_inr: string;
  total_logistics_inr: string;
  gross_total_inr: string;
  logistics_deduction_inr: string | null;
  net_payable_to_farmer_inr: string | null;
  indicative_net_realization_inr: string | null;
  net_realization_pct: string | null;
}

export interface BuyQuote {
  quote_id: string;
  event_id: string;
  buyer_id: number;
  offered_qty_kg: string;
  gross_price_per_kg: string;
  logistics_cost_inr: string;
  net_price_per_kg: string;
  is_surplus_quote: boolean;
  allow_partial_fill: boolean;
  status: BuyQuoteStatus;
  created_at: string;
}

export interface EnrichedBuyQuote extends BuyQuote {
  buyer_name: string;
  buyer_type: BuyerType;
  handling_cost_inr: string;
  transport_cost_inr: string;
  total_logistics_inr: string;
  gross_total_inr: string;
  logistics_deduction_inr: string | null;
  net_payable_to_farmer_inr: string | null;
  indicative_net_realization_inr: string | null;
  net_realization_pct: string | null;
  logistics_breakdown: LogisticsBreakdown;
  apmc_benchmark: ApmcBenchmark;
}

export interface SellEventDetailResponse {
  event: SellEvent;
  lineage: SellEvent[];
  child_events: SellEvent[];
  quotes: BuyQuote[];
}

export interface Order {
  order_id: string;
  root_event_id: string;
  event_id: string;
  quote_id: string;
  buyer_id: number;
  accepted_qty_kg: string;
  agreed_total_inr: string;
  validation_deadline: string;
  status: OrderStatus;
  notes: string | null;
  created_at: string;
}

export interface EnrichedOrder extends Order {
  commodity_id: number;
  commodity_name: string;
  category: CommodityCategory;
  grade: CropGrade;
  pincode: string;
  district: string;
  buyer_name: string;
  buyer_type: BuyerType;
  gross_price_per_kg: string;
  logistics_cost_inr: string;
  pickup_date: string;
}

export interface AcceptSingleResponse {
  order: Order;
  event: SellEvent;
  child_event_id: string | null;
}

export interface AcceptBulkResponse {
  event: SellEvent;
  accepted_orders: Order[];
  skipped_quote_ids: string[];
  child_event_id: string | null;
}

export interface OrderWithdrawResponse {
  order: Order;
  republished_child_event_id: string | null;
}

export interface CancelRootResponse {
  root_event_id: string;
  cancelled_event_ids: string[];
  rejected_quote_count: number;
}

export interface Buyer {
  id: number;
  name: string;
  buyer_type: BuyerType;
  market_id: string | null;
  pincode: string | null;
  district: string;
  latitude: number;
  longitude: number;
  is_active: boolean;
}

export interface BuyerDemandItem {
  id: number;
  buyer_id: number;
  commodity_id: number;
  commodity_name: string;
  category: CommodityCategory;
  demand_date: string;
  target_qty_kg: string;
  remaining_qty_kg: string;
  status: "ACTIVE" | "FULFILLED_SURPLUS";
}

export interface MatchedOpenEvent {
  event_id: string;
  root_event_id: string;
  commodity_id: number;
  commodity_name: string;
  grade: CropGrade;
  sell_mode: SellMode;
  allow_split: boolean;
  original_qty_kg: string;
  remaining_qty_kg: string;
  pincode: string;
  district: string;
  distance_km: number;
  estimated_logistics_inr: string;
  freeze_at: string;
  expires_at: string;
  created_at: string;
}

export interface DashboardSummary {
  total_orders_handled: number;
  total_trade_value_inr: string;
  total_volume_tonnes: string;
  active_open_lots: number;
  avg_time_to_fill_secs: number;
  single_vs_distributed_split: {
    single_count: number;
    single_pct: string;
    distributed_count: number;
    distributed_pct: string;
  };
}

export interface CategoryAnalyticsItem {
  category: CommodityCategory;
  order_count: number;
  volume_tonnes: string;
  total_value_inr: string;
}

export interface BuyerGroupAnalyticsItem {
  buyer_type: BuyerType;
  order_count: number;
  volume_tonnes: string;
  total_value_inr: string;
  share_pct: string;
}

export interface SystemConfigItem {
  config_key: string;
  config_value: string;
  description: string | null;
  updated_at: string;
}

export interface PortalMetrics {
  page_hits: number;
  requests_served: number;
  unique_visitors: number;
}
