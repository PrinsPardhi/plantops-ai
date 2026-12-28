import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, EMPTY, Observable, startWith, Subject, switchMap } from 'rxjs';
import { ApiError } from '../../core/api/api-error';
import { AuthService } from '../../core/auth/auth.service';
import { DocumentList, PlantDocument } from '../../core/documents/document.model';
import { DocumentService } from '../../core/documents/document.service';
import { EmptyState } from '../../shared/ui/empty-state/empty-state';
import { ErrorMessage } from '../../shared/ui/error-message/error-message';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { DocumentTable } from './document-table/document-table';
import { DocumentUpload } from './document-upload/document-upload';

@Component({
  selector: 'app-documents',
  imports: [DocumentTable, DocumentUpload, EmptyState, ErrorMessage, PageHeader],
  templateUrl: './documents.html',
})
export class Documents {
  private readonly documentService = inject(DocumentService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly refreshRequested = new Subject<void>();

  protected readonly canManage = inject(AuthService).canManageDocuments;
  /** Undefined until the first response has arrived. */
  protected readonly documents = signal<DocumentList | undefined>(undefined);
  protected readonly error = signal<string | null>(null);

  constructor() {
    this.refreshRequested
      .pipe(
        startWith(undefined),
        // switchMap stops the previous polling when a refresh starts a new one.
        switchMap(() =>
          this.documentService.watch().pipe(
            catchError((error: ApiError) => {
              this.error.set(error.message);
              return EMPTY;
            }),
          ),
        ),
        takeUntilDestroyed(),
      )
      .subscribe((documents) => {
        this.documents.set(documents);
      });
  }

  protected refresh(): void {
    this.error.set(null);
    this.refreshRequested.next();
  }

  protected delete(document: PlantDocument): void {
    this.change(this.documentService.delete(document.id));
  }

  protected retry(document: PlantDocument): void {
    this.change(this.documentService.retry(document.id));
  }

  private change(request: Observable<unknown>): void {
    this.error.set(null);
    request.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => this.refreshRequested.next(),
      error: (error: ApiError) => this.error.set(error.message),
    });
  }
}
