import { Pipe, PipeTransform } from '@angular/core';

/** 1536 becomes "1.5 KB". */
@Pipe({ name: 'fileSize' })
export class FileSizePipe implements PipeTransform {
  transform(bytes: number): string {
    if (bytes < 1024) {
      return `${bytes} B`;
    }
    const kilobytes = bytes / 1024;
    return kilobytes < 1024 ? `${kilobytes.toFixed(1)} KB` : `${(kilobytes / 1024).toFixed(1)} MB`;
  }
}
