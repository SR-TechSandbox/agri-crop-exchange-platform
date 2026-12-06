import type {
  AcceptBulkResponse,
  AcceptSingleResponse,
  BuyQuote,
  Buyer,
  BuyerDemandItem,
  BuyerGroupAnalyticsItem,
  BuyerType,
  CancelRootResponse,
  CategoryAnalyticsItem,
  CommodityCategory,
  CommodityListResponse,
  CropGrade,
  DashboardSummary,
  EnrichedBuyQuote,
  EnrichedOrder,
  MatchedOpenEvent,
  NearbyBuyersResponse,
  Order,
  OrderWithdrawResponse,
  PincodeInfo,
  PortalMetrics,
  SellEventCreatePayload,
  SellEventDetailResponse,
  SellEventListItem,
  SellEventPublishResponse,
  SystemConfigItem,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function extractErrorMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    if (first?.msg) return first.msg;
  }
  if (detail && typeof detail === "object") {
    const d = detail as { message?: string; detail?: unknown };
    if (typeof d.message === "string") return d.message;
    if (d.detail !== undefined) return extractErrorMessage(d.detail, fallback);
  }
  return fallback;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  const text = await resp.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!resp.ok) {
    const detailObj =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? (parsed as { detail: unknown }).detail
        : parsed;
    const msg = extractErrorMessage(detailObj, `Request failed (${resp.status})`);
    throw new ApiError(resp.status, msg, detailObj);
  }

  return parsed as T;
}

export const api = {
  listCommodities(params?: { category?: CommodityCategory; q?: string }) {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<CommodityListResponse>(`/api/v1/commodities${suffix}`);
  },

  searchPincodes(q: string, limit = 12) {
    const qs = new URLSearchParams({ q, limit: String(limit) });
    return requestJson<PincodeInfo[]>(`/api/v1/pincodes?${qs.toString()}`);
  },

  getNearbyBuyers(pincode: string) {
    return requestJson<NearbyBuyersResponse>(
      `/api/v1/pincodes/${encodeURIComponent(pincode)}/nearby-buyers`
    );
  },

  publishSellEvent(payload: SellEventCreatePayload) {
    return requestJson<SellEventPublishResponse>("/api/v1/sell-events", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listSellEvents(status: string = "OPEN") {
    const qs = new URLSearchParams({ status });
    return requestJson<SellEventListItem[]>(
      `/api/v1/sell-events?${qs.toString()}`
    );
  },

  getSellEvent(eventId: string) {
    return requestJson<SellEventDetailResponse>(
      `/api/v1/sell-events/${encodeURIComponent(eventId)}`
    );
  },

  getEnrichedQuotes(eventId: string) {
    return requestJson<EnrichedBuyQuote[]>(
      `/api/v1/sell-events/${encodeURIComponent(eventId)}/quotes`
    );
  },

  submitQuote(
    eventId: string,
    payload: {
      buyer_id: number;
      offered_qty_kg: number;
      gross_price_per_kg: number;
      logistics_cost_inr: number;
      is_surplus_quote?: boolean;
      allow_partial_fill?: boolean;
    }
  ) {
    return requestJson<BuyQuote>(
      `/api/v1/sell-events/${encodeURIComponent(eventId)}/quotes`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  acceptSingleQuote(eventId: string, quoteId: string) {
    return requestJson<AcceptSingleResponse>(
      `/api/v1/sell-events/${encodeURIComponent(eventId)}/quotes/${encodeURIComponent(quoteId)}/accept`,
      { method: "POST" }
    );
  },

  acceptBulkQuotes(eventId: string, quoteIds?: string[]) {
    return requestJson<AcceptBulkResponse>(
      `/api/v1/sell-events/${encodeURIComponent(eventId)}/accept-bulk`,
      {
        method: "POST",
        body: JSON.stringify(quoteIds ? { quote_ids: quoteIds } : {}),
      }
    );
  },

  cancelRootSellEvent(rootEventId: string) {
    return requestJson<CancelRootResponse>(
      `/api/v1/sell-events/${encodeURIComponent(rootEventId)}/cancel`,
      { method: "POST" }
    );
  },

  listOrders(params?: {
    scope?: "today" | "history" | "all";
    status?: string;
    buyer_id?: number;
    root_event_id?: string;
  }) {
    const qs = new URLSearchParams();
    if (params?.scope) qs.set("scope", params.scope);
    if (params?.status) qs.set("status", params.status);
    if (params?.buyer_id !== undefined) qs.set("buyer_id", String(params.buyer_id));
    if (params?.root_event_id) qs.set("root_event_id", params.root_event_id);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<EnrichedOrder[]>(`/api/v1/orders${suffix}`);
  },

  getOrder(orderId: string) {
    return requestJson<EnrichedOrder>(
      `/api/v1/orders/${encodeURIComponent(orderId)}`
    );
  },

  listOrdersByRoot(rootEventId: string) {
    return requestJson<EnrichedOrder[]>(
      `/api/v1/orders?root_event_id=${encodeURIComponent(rootEventId)}`
    );
  },

  listOrdersByBuyer(buyerId: number) {
    return requestJson<EnrichedOrder[]>(`/api/v1/orders?buyer_id=${buyerId}`);
  },

  renegotiateOrder(
    orderId: string,
    payload: { agreed_total_inr?: number; grade?: CropGrade; notes?: string }
  ) {
    return requestJson<Order>(
      `/api/v1/orders/${encodeURIComponent(orderId)}/renegotiate`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  withdrawOrder(orderId: string, reason?: string) {
    return requestJson<OrderWithdrawResponse>(
      `/api/v1/orders/${encodeURIComponent(orderId)}/withdraw`,
      {
        method: "POST",
        body: JSON.stringify(reason ? { reason } : {}),
      }
    );
  },

  listBuyers(params?: {
    buyer_type?: BuyerType;
    q?: string;
    active_demand_only?: boolean;
    limit?: number;
  }) {
    const qs = new URLSearchParams();
    if (params?.buyer_type) qs.set("buyer_type", params.buyer_type);
    if (params?.q) qs.set("q", params.q);
    if (params?.active_demand_only) qs.set("active_demand_only", "true");
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<Buyer[]>(`/api/v1/buyers${suffix}`);
  },

  getBuyerDemands(buyerId: number, limit = 30) {
    return requestJson<BuyerDemandItem[]>(
      `/api/v1/buyers/${buyerId}/demands?limit=${limit}`
    );
  },

  seedBuyerDemands(buyerId: number, limit = 30) {
    return requestJson<BuyerDemandItem[]>(
      `/api/v1/buyers/${buyerId}/demands/seed?limit=${limit}`,
      { method: "POST" }
    );
  },

  getBuyerMatchedEvents(buyerId: number) {
    return requestJson<MatchedOpenEvent[]>(
      `/api/v1/buyers/${buyerId}/matched-events`
    );
  },

  getDashboardSummary() {
    return requestJson<DashboardSummary>("/api/v1/dashboard/summary");
  },

  getDashboardByCategory() {
    return requestJson<{ items: CategoryAnalyticsItem[] }>(
      "/api/v1/dashboard/by-category"
    );
  },

  getDashboardByBuyerGroup() {
    return requestJson<{ items: BuyerGroupAnalyticsItem[] }>(
      "/api/v1/dashboard/by-buyer-group"
    );
  },

  getSystemConfig() {
    return requestJson<{ items: SystemConfigItem[] }>("/api/v1/config");
  },

  recordPortalVisit() {
    return requestJson<PortalMetrics>("/api/v1/metrics/visit", {
      method: "POST",
    });
  },

  getPortalMetrics() {
    return requestJson<PortalMetrics>("/api/v1/metrics");
  },
};
