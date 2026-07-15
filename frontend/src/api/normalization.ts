import { requestJson } from "./client";

export type NormalizeTypeResult = {
  ticket_type: string;
  raw_rows: number;
  normalized: number;
  skipped_no_ticket_number: number;
};

export type NormalizeResponse = {
  project_id: string;
  results: NormalizeTypeResult[];
  in_scope: number;
  out_of_scope: number;
};

export type ClearTicketsResponse = {
  project_id: string;
  ticket_type: string;
  tickets_deleted: number;
};

export function runNormalization(
  projectId: string,
  ticketTypes: string[]
): Promise<NormalizeResponse> {
  return requestJson<NormalizeResponse>("/normalization/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, ticket_types: ticketTypes }),
  });
}

export function clearTicketsByType(
  projectId: string,
  ticketType: string
): Promise<ClearTicketsResponse> {
  return requestJson<ClearTicketsResponse>("/normalization/tickets", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, ticket_type: ticketType }),
  });
}
