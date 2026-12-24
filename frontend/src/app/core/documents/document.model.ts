export type DocumentStatus = 'pending' | 'processing' | 'ready' | 'failed';

/** Mirrors DocumentResponse in backend/app/schemas/document.py. */
export interface PlantDocument {
  readonly id: string;
  readonly file_name: string;
  readonly file_type: string;
  readonly size_bytes: number;
  readonly status: DocumentStatus;
  readonly error_message: string | null;
  readonly chunk_count: number;
  readonly created_at: string;
}

export interface DocumentList {
  readonly items: readonly PlantDocument[];
  readonly total: number;
}

export function isInProgress(document: PlantDocument): boolean {
  return document.status === 'pending' || document.status === 'processing';
}
