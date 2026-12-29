import { DatePipe } from '@angular/common';
import { Component, input, output, signal } from '@angular/core';
import {
  DOCUMENT_STATUS_LABELS,
  isInProgress,
  PlantDocument,
} from '../../../core/documents/document.model';
import { FileSizePipe } from '../../../shared/ui/file-size/file-size.pipe';

@Component({
  selector: 'app-document-table',
  imports: [DatePipe, FileSizePipe],
  templateUrl: './document-table.html',
  styleUrl: './document-table.scss',
})
export class DocumentTable {
  readonly documents = input.required<readonly PlantDocument[]>();
  readonly total = input.required<number>();
  readonly canManage = input.required<boolean>();
  readonly deleted = output<PlantDocument>();
  readonly retried = output<PlantDocument>();

  /** The document whose delete button was pressed once and needs a second click. */
  protected readonly confirmingId = signal<string | null>(null);

  protected readonly statusLabels = DOCUMENT_STATUS_LABELS;
  protected readonly isInProgress = isInProgress;

  protected confirmDelete(document: PlantDocument): void {
    this.confirmingId.set(null);
    this.deleted.emit(document);
  }
}
