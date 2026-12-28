import { inject, Injectable } from '@angular/core';
import { EMPTY, expand, Observable, switchMap, timer } from 'rxjs';
import { ApiService } from '../api/api.service';
import { DocumentList, isInProgress, PlantDocument } from './document.model';

const POLL_INTERVAL_MS = 2_000;

/** Document requests. In core because both the documents and the chat page need them. */
@Injectable({ providedIn: 'root' })
export class DocumentService {
  private readonly api = inject(ApiService);

  list(): Observable<DocumentList> {
    return this.api.get<DocumentList>('/documents');
  }

  /** Emits the list, and again every two seconds until all documents are processed. */
  watch(): Observable<DocumentList> {
    return this.list().pipe(
      expand((documents) =>
        documents.items.some(isInProgress)
          ? timer(POLL_INTERVAL_MS).pipe(switchMap(() => this.list()))
          : EMPTY,
      ),
    );
  }

  upload(file: File): Observable<PlantDocument> {
    const form = new FormData();
    form.append('file', file);
    return this.api.post<PlantDocument>('/documents/upload', form);
  }

  /** Processes a failed document again. */
  retry(id: string): Observable<PlantDocument> {
    return this.api.post<PlantDocument>(`/documents/${id}/retry`, {});
  }

  delete(id: string): Observable<void> {
    return this.api.delete(`/documents/${id}`);
  }
}
