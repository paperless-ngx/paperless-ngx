import { DOCUMENT, inject, Injectable, OnDestroy } from '@angular/core'
import { GlobalWorkerOptions, PDFWorker } from 'pdfjs-dist/legacy/build/pdf.mjs'

@Injectable({ providedIn: 'root' })
export class PdfWorkerService implements OnDestroy {
  private readonly document = inject(DOCUMENT)
  private worker?: PDFWorker

  getWorker(): PDFWorker {
    if (!this.worker) {
      GlobalWorkerOptions.workerSrc = new URL(
        'assets/js/pdf.worker.min.mjs',
        this.document.baseURI
      ).toString()
      this.worker = new PDFWorker()
    }
    return this.worker
  }

  ngOnDestroy(): void {
    this.worker?.destroy()
  }
}
