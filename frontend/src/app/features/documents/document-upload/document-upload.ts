import { Component, DestroyRef, inject, output, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, concatMap, EMPTY, finalize, from, tap } from 'rxjs';
import { ApiError } from '../../../core/api/api-error';
import { DocumentService } from '../../../core/documents/document.service';
import { Icon } from '../../../shared/ui/icon/icon';

interface FailedUpload {
  readonly fileName: string;
  readonly reason: string;
}

@Component({
  selector: 'app-document-upload',
  imports: [Icon],
  templateUrl: './document-upload.html',
  styleUrl: './document-upload.scss',
})
export class DocumentUpload {
  private readonly documentService = inject(DocumentService);
  private readonly destroyRef = inject(DestroyRef);

  readonly uploaded = output();

  protected readonly uploadingFileName = signal<string | null>(null);
  protected readonly failures = signal<readonly FailedUpload[]>([]);

  protected uploadSelection(input: HTMLInputElement): void {
    const files = Array.from(input.files ?? []);
    // Without this, choosing the same file again would not trigger a change event.
    input.value = '';
    this.failures.set([]);

    from(files)
      .pipe(
        // concatMap uploads one file after the other.
        concatMap((file) => this.uploadFile(file)),
        finalize(() => this.uploadingFileName.set(null)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe(() => this.uploaded.emit());
  }

  private uploadFile(file: File) {
    return this.documentService.upload(file).pipe(
      tap({ subscribe: () => this.uploadingFileName.set(file.name) }),
      // One rejected file must not stop the remaining ones.
      catchError((error: ApiError) => {
        this.failures.update((list) => [...list, { fileName: file.name, reason: error.message }]);
        return EMPTY;
      }),
    );
  }
}
