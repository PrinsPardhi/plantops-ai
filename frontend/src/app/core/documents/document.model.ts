export type DocumentStatus = 'pending' | 'processing' | 'ready' | 'failed';

/** The knowledge graph is built after the text. "none" means that it is switched off. */
export type GraphStatus = 'none' | 'processing' | 'ready' | 'failed';

/** Mirrors DocumentResponse in backend/app/schemas/document.py. */
export interface PlantDocument {
  readonly id: string;
  readonly file_name: string;
  readonly file_type: string;
  readonly size_bytes: number;
  readonly status: DocumentStatus;
  readonly error_message: string | null;
  readonly chunk_count: number;
  readonly graph_status: GraphStatus;
  readonly graph_error: string | null;
  readonly graph_fact_count: number;
  readonly created_at: string;
}

export interface DocumentList {
  readonly items: readonly PlantDocument[];
  readonly total: number;
}

export function isInProgress(document: PlantDocument): boolean {
  return (
    document.status === 'pending' ||
    document.status === 'processing' ||
    document.graph_status === 'processing'
  );
}
