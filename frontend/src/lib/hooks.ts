import { useQuery } from "@tanstack/react-query";
import {
  getIncomeReport,
  getIrrReport,
  getMeta,
  getNetWorthHistory,
  getSummary,
  listAccounts,
  listFxRates,
  listInstruments,
  listPrices,
  listTransactions,
  type IncomeReportParams,
  type IrrReportParams,
  type NetWorthHistoryParams,
  type TransactionFilters,
} from "./api";

export function useAccounts() {
  return useQuery({ queryKey: ["accounts"], queryFn: listAccounts });
}

export function useInstruments() {
  return useQuery({ queryKey: ["instruments"], queryFn: listInstruments });
}

export function useTransactions(filters: TransactionFilters = {}, enabled = true) {
  return useQuery({
    queryKey: ["transactions", filters],
    queryFn: () => listTransactions(filters),
    enabled,
  });
}

export function useTransferGroup(groupId?: string) {
  return useQuery({
    queryKey: ["transactions", "transfer-group", groupId ?? "none"],
    queryFn: () => listTransactions({ transfer_group_id: groupId, limit: 10 }),
    enabled: Boolean(groupId),
  });
}

export function useSummary(date?: string, base?: string, accountId?: number) {
  return useQuery({
    queryKey: ["summary", date ?? "today", base ?? "default", accountId ?? "all"],
    queryFn: () => getSummary(date, base, accountId),
  });
}

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: getMeta, staleTime: Infinity });
}

export function useIncomeReport(params: IncomeReportParams) {
  return useQuery({
    queryKey: [
      "report",
      "income",
      params.from,
      params.to,
      params.base ?? "default",
      params.accountId ?? "all",
    ],
    queryFn: () => getIncomeReport(params),
  });
}

export function useIrrReport(params: IrrReportParams) {
  return useQuery({
    queryKey: ["report", "irr", params.from, params.to, params.base ?? "default"],
    queryFn: () => getIrrReport(params),
  });
}

export function useNetWorthHistory(params: NetWorthHistoryParams) {
  return useQuery({
    queryKey: [
      "report",
      "net-worth",
      params.from ?? "all",
      params.to ?? "today",
      params.base ?? "default",
      params.interval ?? "day",
    ],
    queryFn: () => getNetWorthHistory(params),
  });
}

export function usePrices(instrumentId?: number) {
  return useQuery({
    queryKey: ["prices", instrumentId ?? "all"],
    queryFn: () => listPrices(instrumentId),
  });
}

export function useFxRates() {
  return useQuery({ queryKey: ["fx-rates"], queryFn: listFxRates });
}
