import { AsyncPipe, NgTemplateOutlet } from '@angular/common'
import { HttpClient, HttpResponse } from '@angular/common/http'
import {
  Component,
  inject,
  OnDestroy,
  OnInit,
  signal,
  Type,
  ViewChild,
} from '@angular/core'
import {
  FormArray,
  FormControl,
  FormGroup,
  FormsModule,
  ReactiveFormsModule,
} from '@angular/forms'
import { ActivatedRoute, Router, RouterModule } from '@angular/router'
import {
  NgbDateStruct,
  NgbDropdownModule,
  NgbModal,
  NgbModalRef,
  NgbNav,
  NgbNavChangeEvent,
  NgbNavModule,
} from '@ng-bootstrap/ng-bootstrap'
import { dirtyCheck, DirtyComponent } from '@ngneat/dirty-check-forms'
import { DeviceDetectorService } from 'ngx-device-detector'
import { BehaviorSubject, merge, Observable, of, Subject, timer } from 'rxjs'
import {
  catchError,
  debounceTime,
  distinctUntilChanged,
  filter,
  finalize,
  first,
  map,
  switchMap,
  takeUntil,
  tap,
} from 'rxjs/operators'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import { Correspondent } from 'src/app/data/correspondent'
import { CustomField, CustomFieldDataType } from 'src/app/data/custom-field'
import { CustomFieldInstance } from 'src/app/data/custom-field-instance'
import { DataType } from 'src/app/data/datatype'
import { Document, DocumentVersionInfo } from 'src/app/data/document'
import { DocumentMetadata } from 'src/app/data/document-metadata'
import { DocumentNote } from 'src/app/data/document-note'
import {
  CustomFieldSuggestion,
  DocumentSuggestions,
  mergeSuggestions,
} from 'src/app/data/document-suggestions'
import { DocumentType } from 'src/app/data/document-type'
import { FilterRule } from 'src/app/data/filter-rule'
import {
  FILTER_CORRESPONDENT,
  FILTER_CREATED_AFTER,
  FILTER_CREATED_BEFORE,
  FILTER_DOCUMENT_TYPE,
  FILTER_FULLTEXT_MORELIKE,
  FILTER_HAS_TAGS_ALL,
  FILTER_STORAGE_PATH,
} from 'src/app/data/filter-rule-type'
import { ObjectWithId } from 'src/app/data/object-with-id'
import { StoragePath } from 'src/app/data/storage-path'
import { Tag } from 'src/app/data/tag'
import { SETTINGS_KEYS, SuggestionSource } from 'src/app/data/ui-settings'
import { User } from 'src/app/data/user'
import { Workflow } from 'src/app/data/workflow'
import { WorkflowTriggerType } from 'src/app/data/workflow-trigger'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { CustomDatePipe } from 'src/app/pipes/custom-date.pipe'
import { DocumentTitlePipe } from 'src/app/pipes/document-title.pipe'
import { FileSizePipe } from 'src/app/pipes/file-size.pipe'
import { SafeUrlPipe } from 'src/app/pipes/safeurl.pipe'
import { ComponentRouterService } from 'src/app/services/component-router.service'
import { DocumentListViewService } from 'src/app/services/document-list-view.service'
import { HotKeyService } from 'src/app/services/hot-key.service'
import { OpenDocumentsService } from 'src/app/services/open-documents.service'
import {
  PermissionAction,
  PermissionsService,
  PermissionType,
} from 'src/app/services/permissions.service'
import { CorrespondentService } from 'src/app/services/rest/correspondent.service'
import { CustomFieldsService } from 'src/app/services/rest/custom-fields.service'
import { DocumentTypeService } from 'src/app/services/rest/document-type.service'
import {
  BulkEditSourceMode,
  DocumentService,
} from 'src/app/services/rest/document.service'
import { SavedViewService } from 'src/app/services/rest/saved-view.service'
import { StoragePathService } from 'src/app/services/rest/storage-path.service'
import { TagService } from 'src/app/services/rest/tag.service'
import { UserService } from 'src/app/services/rest/user.service'
import { WorkflowService } from 'src/app/services/rest/workflow.service'
import { SettingsService } from 'src/app/services/settings.service'
import { TaskNotificationService } from 'src/app/services/task-notification.service'
import { ToastService } from 'src/app/services/toast.service'
import { TrashService } from 'src/app/services/trash.service'
import { WebsocketStatusService } from 'src/app/services/websocket-status.service'
import { getFilenameFromContentDisposition } from 'src/app/utils/http'
import { ISODateAdapter } from 'src/app/utils/ngb-iso-date-adapter'
import * as UTIF from 'utif'
import { DocumentDetailFieldID } from '../admin/settings/settings.component'
import { ConfirmDialogComponent } from '../common/confirm-dialog/confirm-dialog.component'
import { PasswordRemovalConfirmDialogComponent } from '../common/confirm-dialog/password-removal-confirm-dialog/password-removal-confirm-dialog.component'
import { ReprocessConfirmDialogComponent } from '../common/confirm-dialog/reprocess-confirm-dialog/reprocess-confirm-dialog.component'
import { RunWorkflowConfirmDialogComponent } from '../common/confirm-dialog/run-workflow-confirm-dialog/run-workflow-confirm-dialog.component'
import { ZoneOcrConfirmDialogComponent } from '../common/confirm-dialog/zone-ocr-confirm-dialog/zone-ocr-confirm-dialog.component'
import { CustomFieldsDropdownComponent } from '../common/custom-fields-dropdown/custom-fields-dropdown.component'
import { CorrespondentEditDialogComponent } from '../common/edit-dialog/correspondent-edit-dialog/correspondent-edit-dialog.component'
import { DocumentTypeEditDialogComponent } from '../common/edit-dialog/document-type-edit-dialog/document-type-edit-dialog.component'
import { EditDialogMode } from '../common/edit-dialog/edit-dialog.component'
import { StoragePathEditDialogComponent } from '../common/edit-dialog/storage-path-edit-dialog/storage-path-edit-dialog.component'
import { TagEditDialogComponent } from '../common/edit-dialog/tag-edit-dialog/tag-edit-dialog.component'
import { EmailDocumentDialogComponent } from '../common/email-document-dialog/email-document-dialog.component'
import { CheckComponent } from '../common/input/check/check.component'
import { DateComponent } from '../common/input/date/date.component'
import { DocumentLinkComponent } from '../common/input/document-link/document-link.component'
import { MonetaryComponent } from '../common/input/monetary/monetary.component'
import { NumberComponent } from '../common/input/number/number.component'
import { PermissionsFormComponent } from '../common/input/permissions/permissions-form/permissions-form.component'
import { SelectComponent } from '../common/input/select/select.component'
import { TagsComponent } from '../common/input/tags/tags.component'
import { TextComponent } from '../common/input/text/text.component'
import { TextAreaComponent } from '../common/input/textarea/textarea.component'
import { UrlComponent } from '../common/input/url/url.component'
import { PageHeaderComponent } from '../common/page-header/page-header.component'
import { PdfEditorEditMode } from '../common/pdf-editor/pdf-editor-edit-mode'
import { PDFEditorComponent } from '../common/pdf-editor/pdf-editor.component'
import { PngxPdfViewerComponent } from '../common/pdf-viewer/pdf-viewer.component'
import {
  PdfRenderMode,
  PdfZoomLevel,
  PdfZoomScale,
  PngxPdfDocumentProxy,
} from '../common/pdf-viewer/pdf-viewer.types'
import { ShareLinksDialogComponent } from '../common/share-links-dialog/share-links-dialog.component'
import { SuggestionsDropdownComponent } from '../common/suggestions-dropdown/suggestions-dropdown.component'
import { DocumentNotesComponent } from '../document-notes/document-notes.component'
import { ComponentWithPermissions } from '../with-permissions/with-permissions.component'
import { CustomFieldSuggestionComponent } from './custom-field-suggestion.component'
import { DocumentBarcodesComponent } from './document-barcodes/document-barcodes.component'
import { DocumentHistoryComponent } from './document-history/document-history.component'
import { DocumentVersionDropdownComponent } from './document-version-dropdown/document-version-dropdown.component'
import { MetadataCollapseComponent } from './metadata-collapse/metadata-collapse.component'

enum DocumentDetailNavIDs {
  Details = 1,
  Content = 2,
  Metadata = 3,
  Preview = 4,
  Notes = 5,
  Permissions = 6,
  History = 7,
  Duplicates = 8,
}

enum ContentRenderType {
  PDF = 'pdf',
  Image = 'image',
  Text = 'text',
  Other = 'other',
  Unknown = 'unknown',
  TIFF = 'tiff',
}

interface IncomingDocumentUpdate {
  document_id: number
  modified: string
}

@Component({
  selector: 'pngx-document-detail',
  templateUrl: './document-detail.component.html',
  styleUrls: ['./document-detail.component.scss'],
  imports: [
    PageHeaderComponent,
    CustomFieldsDropdownComponent,
    CustomFieldSuggestionComponent,
    DocumentNotesComponent,
    DocumentHistoryComponent,
    CheckComponent,
    DateComponent,
    DocumentLinkComponent,
    MetadataCollapseComponent,
    DocumentBarcodesComponent,
    PermissionsFormComponent,
    SelectComponent,
    TagsComponent,
    TextComponent,
    NumberComponent,
    MonetaryComponent,
    UrlComponent,
    SuggestionsDropdownComponent,
    CustomDatePipe,
    FileSizePipe,
    IfPermissionsDirective,
    AsyncPipe,
    FormsModule,
    ReactiveFormsModule,
    NgTemplateOutlet,
    SafeUrlPipe,
    NgbNavModule,
    NgbDropdownModule,
    BootstrapIconComponent,
    TextAreaComponent,
    RouterModule,
    PngxPdfViewerComponent,
    DocumentVersionDropdownComponent,
  ],
})
export class DocumentDetailComponent
  extends ComponentWithPermissions
  implements OnInit, OnDestroy, DirtyComponent
{
  PdfRenderMode = PdfRenderMode

  documentsService = inject(DocumentService)
  private route = inject(ActivatedRoute)
  private tagService = inject(TagService)
  private correspondentService = inject(CorrespondentService)
  private documentTypeService = inject(DocumentTypeService)
  private router = inject(Router)
  private modalService = inject(NgbModal)
  private openDocumentService = inject(OpenDocumentsService)
  private documentListViewService = inject(DocumentListViewService)
  private documentTitlePipe = inject(DocumentTitlePipe)
  private toastService = inject(ToastService)
  private taskNotifications = inject(TaskNotificationService)
  private trashService = inject(TrashService)
  private settings = inject(SettingsService)
  private storagePathService = inject(StoragePathService)
  private permissionsService = inject(PermissionsService)
  private userService = inject(UserService)
  private customFieldsService = inject(CustomFieldsService)
  private http = inject(HttpClient)
  private hotKeyService = inject(HotKeyService)
  private componentRouterService = inject(ComponentRouterService)
  private deviceDetectorService = inject(DeviceDetectorService)
  private savedViewService = inject(SavedViewService)
  private readonly workflowService = inject(WorkflowService)
  private readonly websocketStatusService = inject(WebsocketStatusService)
  private readonly useNativePdfViewerSetting = this.settings.getSignal<boolean>(
    SETTINGS_KEYS.USE_NATIVE_PDF_VIEWER
  )
  private readonly aiEnabledSetting = this.settings.getSignal<boolean>(
    SETTINGS_KEYS.AI_ENABLED
  )
  private readonly showThumbnailOverlaySetting =
    this.settings.getSignal<boolean>(
      SETTINGS_KEYS.DOCUMENT_EDITING_OVERLAY_THUMBNAIL
    )
  private readonly autoSuggestSetting = this.settings.getSignal<boolean>(
    SETTINGS_KEYS.DOCUMENT_EDITING_AUTO_SUGGEST
  )
  private readonly suggestionSourceSetting =
    this.settings.getSignal<SuggestionSource>(
      SETTINGS_KEYS.DOCUMENT_EDITING_SUGGESTION_SOURCE
    )
  private readonly hiddenFieldsSetting = this.settings.getSignal<
    DocumentDetailFieldID[]
  >(SETTINGS_KEYS.DOCUMENT_DETAILS_HIDDEN_FIELDS)

  @ViewChild('inputTitle')
  titleInput: TextComponent

  @ViewChild('tagsInput') tagsInput: TagsComponent

  expandOriginalMetadata = false
  expandArchivedMetadata = false

  readonly error = signal<any>(undefined)

  readonly networkActive = signal(false)
  readonly zoneOcrRunning = signal(false)

  readonly documentId = signal<number>(undefined)
  readonly document = signal<Document>(undefined)
  readonly documentDetailsLoaded = signal(false)
  readonly metadata = signal<DocumentMetadata>(undefined)
  readonly suggestions = signal<DocumentSuggestions>(undefined)
  readonly suggestionsLoading = signal(false)
  // per-document, resets on navigation
  readonly suggestionSourceOverride = signal<SuggestionSource>(null)
  readonly fetchedSuggestionSources = signal<SuggestionSource[]>([])
  readonly users = signal<User[]>(undefined)

  readonly title = signal<string>(undefined)
  titleSubject: Subject<string> = new Subject()
  readonly previewUrl = signal<string>(undefined)
  readonly pdfSource = signal<string>(undefined)
  readonly previewRevision = signal(0)
  readonly pdfPassword = signal<string>(undefined)
  readonly thumbUrl = signal<string>(undefined)
  readonly previewText = signal<string>(undefined)
  readonly previewLoaded = signal(false)
  readonly pdfPreviewFailed = signal(false)
  readonly tiffURL = signal<string>(undefined)
  readonly tiffError = signal<string>(undefined)

  // Versioning
  readonly selectedVersionId = signal<number>(undefined)

  readonly correspondents = signal<Correspondent[]>(undefined)
  readonly documentTypes = signal<DocumentType[]>(undefined)
  readonly storagePaths = signal<StoragePath[]>(undefined)
  readonly manualWorkflows = signal<Workflow[]>([])

  documentForm: FormGroup = new FormGroup({
    title: new FormControl(''),
    content: new FormControl(''),
    created: new FormControl(),
    correspondent: new FormControl(),
    document_type: new FormControl(),
    storage_path: new FormControl(),
    archive_serial_number: new FormControl(),
    tags: new FormControl([]),
    permissions_form: new FormControl(null),
    custom_fields: new FormArray([]),
  })

  readonly previewCurrentPage = signal(1)
  readonly previewNumPages = signal<number>(undefined)
  readonly previewZoomSetting = signal<PdfZoomLevel>(PdfZoomLevel.One)
  readonly previewZoomScale = signal<PdfZoomScale>(PdfZoomScale.PageWidth)

  store: BehaviorSubject<any>
  isDirty$: Observable<boolean>
  unsubscribeNotifier: Subject<any> = new Subject()
  docChangeNotifier: Subject<any> = new Subject()
  versionChangeNotifier: Subject<void> = new Subject()
  private incomingUpdateModal: NgbModalRef
  private pendingIncomingUpdate: IncomingDocumentUpdate
  private lastLocalSaveModified: string | null = null
  private printIframe: HTMLIFrameElement | null = null
  private printBlobUrl: string | null = null

  requiresPassword: boolean = false
  password: string

  ogDate: Date

  readonly customFields = signal<CustomField[]>(undefined)

  readonly downloading = signal(false)
  public useFormattedFilename: boolean = false

  public readonly CustomFieldDataType = CustomFieldDataType

  public readonly ContentRenderType = ContentRenderType

  public readonly DataType = DataType

  public readonly DocumentDetailFieldID = DocumentDetailFieldID

  @ViewChild('nav') nav: NgbNav
  @ViewChild('pdfPreview') set pdfPreview(element) {
    // this gets called when component added or removed from DOM
    if (
      element &&
      element.nativeElement.offsetParent !== null &&
      this.nav?.activeId == DocumentDetailNavIDs.Preview
    ) {
      // its visible
      setTimeout(() => this.nav?.select(DocumentDetailNavIDs.Details))
    }
  }

  DocumentDetailNavIDs = DocumentDetailNavIDs
  readonly activeNavID = signal<number>(undefined)

  titleKeyUp(event) {
    this.titleSubject.next(event.target?.value)
  }

  get useNativePdfViewer(): boolean {
    return this.useNativePdfViewerSetting()
  }

  get isMobile(): boolean {
    return this.deviceDetectorService.isMobile()
  }

  get aiEnabled(): boolean {
    return this.aiEnabledSetting()
  }

  get autoSuggest(): boolean {
    return this.autoSuggestSetting()
  }

  get defaultSuggestionSource(): SuggestionSource {
    return this.aiEnabled ? this.suggestionSourceSetting() : SuggestionSource.ML
  }

  get suggestionSource(): SuggestionSource {
    if (!this.aiEnabled) return SuggestionSource.ML
    return this.suggestionSourceOverride() ?? this.defaultSuggestionSource
  }

  get archiveContentRenderType(): ContentRenderType {
    const hasArchiveVersion =
      this.metadata()?.has_archive_version ??
      !!this.document()?.archived_file_name
    return hasArchiveVersion
      ? this.getRenderType('application/pdf')
      : this.getRenderType(
          this.metadata()?.original_mime_type || this.document()?.mime_type
        )
  }

  get originalContentRenderType(): ContentRenderType {
    return this.getRenderType(
      this.metadata()?.original_mime_type || this.document()?.mime_type
    )
  }

  get showThumbnailOverlay(): boolean {
    return this.showThumbnailOverlaySetting()
  }

  isFieldHidden(fieldId: DocumentDetailFieldID): boolean {
    return this.hiddenFieldsSetting().includes(fieldId)
  }

  private getRenderType(mimeType: string): ContentRenderType {
    if (!mimeType) return ContentRenderType.Unknown
    if (mimeType === 'application/pdf') {
      return ContentRenderType.PDF
    } else if (
      ['text/plain', 'application/csv', 'text/csv'].includes(mimeType)
    ) {
      return ContentRenderType.Text
    } else if (mimeType.indexOf('tiff') >= 0) {
      return ContentRenderType.TIFF
    } else if (mimeType?.indexOf('image/') === 0) {
      return ContentRenderType.Image
    }
    return ContentRenderType.Other
  }

  private updatePdfSource() {
    this.pdfPreviewFailed.set(false)
    this.pdfSource.set(this.previewUrl())
    this.pdfPassword.set(this.password)
  }

  private loadMetadataForSelectedVersion() {
    this.previewText.set(undefined)
    const selectedVersionId = this.getSelectedNonLatestVersionId()
    this.documentsService
      .getMetadata(this.documentId(), selectedVersionId)
      .pipe(
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier),
        takeUntil(this.versionChangeNotifier)
      )
      .subscribe({
        next: (result) => {
          this.metadata.set(result)
          this.tiffURL.set(null)
          this.tiffError.set(null)
          if (this.archiveContentRenderType === ContentRenderType.Text) {
            this.loadTextPreview()
          } else if (this.archiveContentRenderType === ContentRenderType.TIFF) {
            this.tryRenderTiff()
          }
          if (
            this.archiveContentRenderType !== ContentRenderType.PDF ||
            this.useNativePdfViewer
          ) {
            this.previewLoaded.set(true)
          }
        },
        error: (error) => {
          this.metadata.set({}) // allow display to fallback to <object> tag
          this.toastService.showError(
            $localize`Error retrieving metadata`,
            error
          )
        },
      })
  }

  private loadTextPreview() {
    this.http
      .get(this.previewUrl(), { responseType: 'text' })
      .pipe(
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier),
        takeUntil(this.versionChangeNotifier)
      )
      .subscribe({
        next: (res) => this.previewText.set(res.toString()),
        error: (err) =>
          this.previewText.set(
            $localize`An error occurred loading content: ${
              err.message ?? err.toString()
            }`
          ),
      })
  }

  get isRTL() {
    if (!this.metadata()?.lang) return false
    else {
      return ['ar', 'he', 'fe'].includes(this.metadata().lang)
    }
  }

  private mapDocToForm(doc: Document): any {
    return {
      ...doc,
      permissions_form: { owner: doc.owner, set_permissions: doc.permissions },
    }
  }

  private mapFormToDoc(value: any): any {
    const docValues = { ...value }
    docValues['owner'] = value['permissions_form']?.owner
    docValues['set_permissions'] = value['permissions_form']?.set_permissions
    delete docValues['permissions_form']
    return docValues
  }

  private prepareForm(doc: Document): void {
    this.documentForm.reset(this.mapDocToForm(doc), { emitEvent: false })
    if (!this.userCanEditDoc(doc)) {
      this.documentForm.disable({ emitEvent: false })
    } else {
      this.documentForm.enable({ emitEvent: false })
    }
    if (doc.__changedFields) {
      doc.__changedFields.forEach((field) => {
        if (field === 'owner' || field === 'set_permissions') {
          this.documentForm.get('permissions_form')?.markAsDirty()
        } else {
          this.documentForm.get(field)?.markAsDirty()
        }
      })
    }
  }

  private setupDirtyTracking(
    currentDocument: Document,
    originalDocument: Document
  ): void {
    this.store = new BehaviorSubject({
      title: originalDocument.title,
      content: originalDocument.content,
      created: originalDocument.created,
      correspondent: originalDocument.correspondent,
      document_type: originalDocument.document_type,
      storage_path: originalDocument.storage_path,
      archive_serial_number: originalDocument.archive_serial_number,
      tags: [...originalDocument.tags],
      permissions_form: {
        owner: originalDocument.owner,
        set_permissions: originalDocument.permissions,
      },
      custom_fields: [...originalDocument.custom_fields],
    })
    this.isDirty$ = dirtyCheck(this.documentForm, this.store.asObservable())
    this.isDirty$
      .pipe(
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier)
      )
      .subscribe((dirty) =>
        this.openDocumentService.setDirty(
          currentDocument,
          dirty,
          this.getChangedFields()
        )
      )
  }

  private loadDocument(
    documentId: number,
    forceRemote: boolean = false,
    onComplete?: () => void
  ): void {
    this.documentDetailsLoaded.set(false)
    let redirectedToRoot = false
    this.closeIncomingUpdateModal()
    this.pendingIncomingUpdate = null
    this.selectedVersionId.set(documentId)
    this.lastLocalSaveModified = null
    this.previewUrl.set(
      this.documentsService.getPreviewUrl(this.selectedVersionId())
    )
    this.updatePdfSource()
    this.thumbUrl.set(
      this.documentsService.getThumbUrl(this.selectedVersionId())
    )
    this.documentsService
      .get(documentId)
      .pipe(
        catchError((error) => {
          if (error?.status === 404) {
            // if not found, check if there's root document that exists and redirect if so
            return this.documentsService.getRootId(documentId).pipe(
              map((result) => {
                const rootId = result?.root_id
                if (rootId && rootId !== documentId) {
                  const section =
                    this.route.snapshot.paramMap.get('section') || 'details'
                  redirectedToRoot = true
                  this.router.navigate(['documents', rootId, section], {
                    replaceUrl: true,
                  })
                }
                return null
              }),
              catchError(() => of(null))
            )
          }
          // 404 is handled in the subscribe below
          return of(null)
        }),
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier),
        finalize(() => onComplete?.())
      )
      .subscribe({
        next: (doc) => {
          if (!doc) {
            if (redirectedToRoot) {
              return
            }
            this.router.navigate(['404'], { replaceUrl: true })
            return
          }
          this.documentId.set(doc.id)
          this.documentDetailsLoaded.set(true)
          this.suggestions.set(null)
          this.suggestionSourceOverride.set(null)
          this.fetchedSuggestionSources.set([])
          const openDocument = this.openDocumentService.getOpenDocument(
            this.documentId()
          )
          // update duplicate documents if present
          if (openDocument && doc?.duplicate_documents) {
            openDocument.duplicate_documents = doc.duplicate_documents
            this.openDocumentService.save()
          }
          // use server versions
          if (openDocument) {
            openDocument.versions = doc.versions
            if (!openDocument.__changedFields?.includes('content')) {
              openDocument.content = doc.content
            }
          }
          let useDoc = openDocument || doc
          if (openDocument && forceRemote) {
            Object.assign(openDocument, doc)
            openDocument.__changedFields = []
            this.openDocumentService.setDirty(openDocument, false)
            this.openDocumentService.save()
            useDoc = openDocument
          } else if (openDocument) {
            if (new Date(doc.modified) > new Date(openDocument.modified)) {
              if (this.hasLocalEdits(openDocument)) {
                this.showIncomingUpdateModal(doc.modified)
              } else {
                // No local edits to preserve, so keep the tab in sync automatically.
                Object.assign(openDocument, doc)
                openDocument.__changedFields = []
                this.openDocumentService.setDirty(openDocument, false)
                this.openDocumentService.save()
                useDoc = openDocument
              }
            }
          } else {
            this.openDocumentService
              .openDocument(doc)
              .pipe(
                first(),
                takeUntil(this.unsubscribeNotifier),
                takeUntil(this.docChangeNotifier)
              )
              .subscribe()
          }
          this.updateComponent(useDoc)
          if (forceRemote) {
            this.previewRevision.update((revision) => revision + 1)
          }
          this.titleSubject
            .pipe(
              debounceTime(1000),
              distinctUntilChanged(),
              takeUntil(this.docChangeNotifier),
              takeUntil(this.unsubscribeNotifier)
            )
            .subscribe((titleValue) => {
              if (titleValue !== this.titleInput.value) return
              this.title.set(titleValue)
              this.documentForm.patchValue({ title: titleValue })
              this.documentForm.get('title').markAsDirty()
            })
          const keepContentEdits =
            useDoc.__selectedVersionId === this.selectedVersionId() &&
            !!useDoc.__changedFields?.includes('content')
          this.setupDirtyTracking(useDoc, doc)
          // Maybe load the stored version
          if (useDoc.__selectedVersionId) {
            this.selectVersion(this.selectedVersionId(), keepContentEdits)
          }
        },
      })
  }

  private hasLocalEdits(doc: Document): boolean {
    return (
      this.openDocumentService.isDirty(doc) || !!doc.__changedFields?.length
    )
  }

  private showIncomingUpdateModal(modified: string): void {
    if (this.incomingUpdateModal) return

    const modal = this.modalService.open(ConfirmDialogComponent, {
      backdrop: 'static',
    })
    this.incomingUpdateModal = modal

    let formattedModified = null
    const parsed = new Date(modified)
    formattedModified = parsed.toLocaleString()

    modal.componentInstance.title = $localize`Document was updated`
    modal.componentInstance.messageBold = $localize`Document was updated at ${formattedModified}.`
    modal.componentInstance.message = $localize`Reload to discard your local unsaved edits and load the latest remote version.`
    modal.componentInstance.btnClass = 'btn-warning'
    modal.componentInstance.btnCaption = $localize`Reload`
    modal.componentInstance.cancelBtnCaption = $localize`Dismiss`

    modal.componentInstance.confirmClicked.pipe(first()).subscribe(() => {
      modal.componentInstance.buttonsEnabled.set(false)
      modal.close()
      this.reloadRemoteVersion()
    })
    modal.result.finally(() => {
      this.incomingUpdateModal = null
    })
  }

  private closeIncomingUpdateModal() {
    if (!this.incomingUpdateModal) return
    this.incomingUpdateModal.close()
    this.incomingUpdateModal = null
  }

  private flushPendingIncomingUpdate() {
    if (!this.pendingIncomingUpdate || this.networkActive()) return
    const pendingUpdate = this.pendingIncomingUpdate
    this.pendingIncomingUpdate = null
    this.handleIncomingDocumentUpdated(pendingUpdate)
  }

  private handleIncomingDocumentUpdated(data: IncomingDocumentUpdate): void {
    if (
      !this.documentId() ||
      !this.document() ||
      data.document_id !== this.documentId()
    )
      return
    if (this.networkActive()) {
      this.pendingIncomingUpdate = data
      return
    }
    // If modified timestamp of the incoming update is the same as the last local save,
    // we assume this update is from our own save and dont notify
    const incomingModified = data.modified
    if (
      incomingModified &&
      this.lastLocalSaveModified &&
      incomingModified === this.lastLocalSaveModified
    ) {
      this.lastLocalSaveModified = null
      return
    }
    this.lastLocalSaveModified = null

    if (this.openDocumentService.isDirty(this.document())) {
      this.showIncomingUpdateModal(data.modified)
    } else {
      this.docChangeNotifier.next(this.documentId())
      this.loadDocument(this.documentId(), true)
      this.toastService.showInfo(
        $localize`Document reloaded with latest changes.`
      )
    }
  }

  private reloadRemoteVersion() {
    if (!this.documentId()) return

    this.closeIncomingUpdateModal()
    this.docChangeNotifier.next(this.documentId())
    this.loadDocument(this.documentId(), true)
    this.toastService.showInfo($localize`Document reloaded.`)
  }

  ngOnInit(): void {
    this.setZoom(
      this.settings.get(SETTINGS_KEYS.PDF_VIEWER_ZOOM_SETTING) as PdfZoomScale
    )
    this.documentForm.valueChanges
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe((values) => {
        this.error.set(null)
        Object.assign(this.document(), this.mapFormToDoc(values))
      })

    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.Correspondent
      )
    ) {
      this.correspondentService
        .listAll()
        .pipe(first(), takeUntil(this.unsubscribeNotifier))
        .subscribe((result) => this.correspondents.set(result.results))
    }
    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.DocumentType
      )
    ) {
      this.documentTypeService
        .listAll()
        .pipe(first(), takeUntil(this.unsubscribeNotifier))
        .subscribe((result) => this.documentTypes.set(result.results))
    }
    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.StoragePath
      )
    ) {
      this.storagePathService
        .listAll()
        .pipe(first(), takeUntil(this.unsubscribeNotifier))
        .subscribe((result) => this.storagePaths.set(result.results))
    }
    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.User
      )
    ) {
      this.userService
        .listAll()
        .pipe(first(), takeUntil(this.unsubscribeNotifier))
        .subscribe((result) => this.users.set(result.results))
    }
    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.Workflow
      )
    ) {
      this.workflowService
        .list(1, 100000, null, null, {
          trigger_type: WorkflowTriggerType.Manual,
          enabled: true,
        })
        .pipe(first(), takeUntil(this.unsubscribeNotifier))
        .subscribe((result) => this.manualWorkflows.set(result.results))
    }

    this.getCustomFields()

    this.websocketStatusService
      .onDocumentUpdated()
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe((data) => this.handleIncomingDocumentUpdated(data))

    this.route.paramMap
      .pipe(
        filter(
          (paramMap) =>
            +paramMap.get('id') !== this.documentId() &&
            paramMap.get('section')?.length > 0
        ),
        takeUntil(this.unsubscribeNotifier)
      )
      .subscribe((paramMap) => {
        const documentId = +paramMap.get('id')
        this.docChangeNotifier.next(documentId)
        this.loadDocument(documentId)
      })

    this.route.paramMap
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe((paramMap) => {
        const section = paramMap.get('section')
        if (section) {
          const navIDKey: string = Object.keys(DocumentDetailNavIDs).find(
            (navID) => navID.toLowerCase() == section
          )
          if (navIDKey) {
            this.activeNavID.set(DocumentDetailNavIDs[navIDKey])
          }
        } else if (paramMap.get('id')) {
          this.router.navigate(['documents', +paramMap.get('id'), 'details'], {
            replaceUrl: true,
          })
        }
      })

    this.hotKeyService
      .addShortcut({
        keys: 'control.arrowright',
        description: $localize`Next document`,
      })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        if (this.hasNext()) this.nextDoc()
      })

    this.hotKeyService
      .addShortcut({
        keys: 'control.arrowleft',
        description: $localize`Previous document`,
      })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        if (this.hasPrevious()) this.previousDoc()
      })

    this.hotKeyService
      .addShortcut({ keys: 'escape', description: $localize`Close document` })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        this.close()
      })

    this.hotKeyService
      .addShortcut({ keys: 'control.s', description: $localize`Save document` })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        if (this.openDocumentService.isDirty(this.document())) this.save()
      })

    this.hotKeyService
      .addShortcut({
        keys: 'control.shift.s',
        description: $localize`Save and close / next`,
      })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        if (this.openDocumentService.isDirty(this.document())) {
          if (this.hasNext()) this.saveEditNext()
          else this.save(true)
        }
      })
  }

  ngOnDestroy(): void {
    this.cleanupPrintDocument()
    this.unsubscribeNotifier.next(this)
    this.unsubscribeNotifier.complete()
  }

  onNavChange(navChangeEvent: NgbNavChangeEvent) {
    const [foundNavIDkey] = Object.entries(DocumentDetailNavIDs).find(
      ([, navIDValue]) => navIDValue == navChangeEvent.nextId
    )
    if (foundNavIDkey)
      this.router.navigate([
        'documents',
        this.documentId(),
        foundNavIDkey.toLowerCase(),
      ])
  }

  updateComponent(doc: Document) {
    this.document.set(doc)
    // Load the selected version, or default to API first (newest)
    const versions = doc.versions ?? []
    const selectedVersion =
      versions.find((v) => v.id === doc.__selectedVersionId) ?? versions[0]
    this.selectedVersionId.set(selectedVersion?.id ?? doc.id)
    this.previewLoaded.set(false)
    this.requiresPassword = false
    this.updateFormForCustomFields()
    this.loadMetadataForSelectedVersion()
    if (
      this.autoSuggest &&
      this.permissionsService.currentUserHasObjectPermissions(
        PermissionAction.Change,
        doc
      ) &&
      this.permissionsService.currentUserCan(
        PermissionAction.Change,
        PermissionType.Document
      )
    ) {
      this.tagService.getCachedMany(doc.tags).subscribe((tags) => {
        // only show suggestions if document has inbox tags
        if (tags.some((tag) => tag.is_inbox_tag)) {
          this.getSuggestions()
        }
      })
    }
    this.title.set(this.documentTitlePipe.transform(doc.title))
    this.prepareForm(doc)

    if (
      this.activeNavID() === DocumentDetailNavIDs.Duplicates &&
      !doc?.duplicate_documents?.length
    ) {
      this.activeNavID.set(DocumentDetailNavIDs.Details)
    }
  }

  // Update file preview and download target to a specific version (by document id)
  selectVersion(versionId: number, keepContentEdits: boolean = false) {
    this.versionChangeNotifier.next()
    this.selectedVersionId.set(versionId)
    // remember so the version can be restored when returning to the document
    this.document().__selectedVersionId = versionId
    this.openDocumentService.save()
    this.previewLoaded.set(false)
    this.previewUrl.set(
      this.documentsService.getPreviewUrl(
        this.documentId(),
        false,
        this.selectedVersionId()
      )
    )
    this.updatePdfSource()
    this.thumbUrl.set(
      this.documentsService.getThumbUrl(
        this.documentId(),
        this.selectedVersionId()
      )
    )
    this.loadMetadataForSelectedVersion()
    this.documentsService
      .get(this.documentId(), this.selectedVersionId(), 'content')
      .pipe(
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier),
        takeUntil(this.versionChangeNotifier)
      )
      .subscribe({
        next: (doc) => {
          const content = doc?.content ?? ''
          if (keepContentEdits) {
            this.store.next({ ...this.store.value, content })
          } else {
            // Update in-place and avoid the debounce wait
            this.store.value.content = content
            this.documentForm.patchValue({ content })
            this.documentForm.get('content').markAsPristine()
          }
        },
        error: (error) => {
          this.toastService.showError(
            $localize`Error retrieving version content`,
            error
          )
        },
      })
  }

  onVersionSelected(versionId: number) {
    if (versionId === this.selectedVersionId()) return
    // Bail if the selected version was just deleted.
    const selectedVersionExists = this.document()?.versions?.some(
      (v) => v.id === this.selectedVersionId()
    )
    if (this.networkActive() && selectedVersionExists) return
    if (
      !selectedVersionExists ||
      this.documentForm.get('content').value === this.store.value.content
    ) {
      this.selectVersion(versionId)
      return
    }

    // Confirm any unsaved content changes
    const modal = this.modalService.open(ConfirmDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.title = $localize`Unsaved Changes`
    modal.componentInstance.messageBold = $localize`You have unsaved changes to the content of this version.`
    modal.componentInstance.message = $localize`Switching versions will discard them.`
    modal.componentInstance.btnClass = 'btn-secondary'
    modal.componentInstance.btnCaption = $localize`Discard and switch`
    modal.componentInstance.alternativeBtnClass = 'btn-primary'
    modal.componentInstance.alternativeBtnCaption = $localize`Save and switch`
    modal.componentInstance.confirmClicked.pipe(first()).subscribe(() => {
      modal.close()
      this.selectVersion(versionId)
    })
    modal.componentInstance.alternativeClicked.pipe(first()).subscribe(() => {
      modal.close()
      this.save(false, () => this.selectVersion(versionId))
    })
  }

  onVersionsUpdated(versions: DocumentVersionInfo[]) {
    this.document().versions = versions
    const openDoc = this.openDocumentService.getOpenDocument(this.documentId())
    if (openDoc) {
      openDoc.versions = versions
      this.openDocumentService.save()
    }
  }

  get customFieldFormFields(): FormArray {
    return this.documentForm.get('custom_fields') as FormArray
  }

  getSuggestions(source: SuggestionSource = this.suggestionSource) {
    const sources = (
      source === SuggestionSource.Both
        ? [SuggestionSource.ML, SuggestionSource.AI]
        : [source]
    ).filter((s) => !this.fetchedSuggestionSources().includes(s))
    if (!sources.length) return

    this.suggestionsLoading.set(true)
    merge(
      ...sources.map((s) =>
        (s === SuggestionSource.AI
          ? this.documentsService.getAiSuggestions(this.documentId())
          : this.documentsService.getSuggestions(this.documentId())
        ).pipe(
          first(),
          map((result) => ({ source: s, result })),
          catchError((error) => {
            this.toastService.showError(
              $localize`Error retrieving suggestions.`,
              error
            )
            return of(null)
          })
        )
      )
    )
      .pipe(
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier),
        finalize(() => this.suggestionsLoading.set(false))
      )
      .subscribe((response) => {
        if (!response) return
        this.fetchedSuggestionSources.update((f) => [...f, response.source])
        this.suggestions.set(
          mergeSuggestions(this.suggestions(), response.result)
        )
      })
  }

  private openCreateDialog(
    dialog: Type<unknown>,
    typeName: string,
    newName: string
  ): NgbModalRef {
    const modal = this.modalService.open(dialog, { backdrop: 'static' })
    modal.componentInstance.dialogMode.set(EditDialogMode.CREATE)
    if (newName) modal.componentInstance.object = { name: newName }
    modal.componentInstance.failed
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe((error) => {
        this.toastService.showError(
          $localize`Error occurred while creating ${typeName}.`,
          error
        )
      })
    return modal
  }

  createTag(newName: string) {
    const modal = this.openCreateDialog(
      TagEditDialogComponent,
      $localize`tag`,
      newName
    )
    modal.componentInstance.succeeded
      .pipe(
        tap((newTag: Tag) => {
          // remove from suggestions if present
          if (this.suggestions()) {
            this.suggestions.set({
              ...this.suggestions(),
              suggested_tags: (this.suggestions().suggested_tags ?? []).filter(
                (tag) => tag !== newTag.name
              ),
            })
          }
        }),
        switchMap((newTag: Tag) => {
          return this.tagService
            .listAll()
            .pipe(map((tags) => ({ newTag, tags })))
        }),
        takeUntil(this.unsubscribeNotifier)
      )
      .subscribe(({ newTag, tags }) => {
        this.tagsInput.tags = tags.results
        this.tagsInput.addTag(newTag.id)
      })
  }

  createDocumentType(newName: string) {
    const modal = this.openCreateDialog(
      DocumentTypeEditDialogComponent,
      $localize`document type`,
      newName
    )
    modal.componentInstance.succeeded
      .pipe(
        switchMap((newDocumentType) => {
          return this.documentTypeService
            .listAll()
            .pipe(map((documentTypes) => ({ newDocumentType, documentTypes })))
        })
      )
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(({ newDocumentType, documentTypes }) => {
        this.documentTypes.set(documentTypes.results)
        this.documentForm.get('document_type').setValue(newDocumentType.id)
        this.documentForm.get('document_type').markAsDirty()
        if (this.suggestions()) {
          this.suggestions.set({
            ...this.suggestions(),
            suggested_document_types: (
              this.suggestions().suggested_document_types ?? []
            ).filter((dt) => dt !== newName),
          })
        }
      })
  }

  createCorrespondent(newName: string) {
    const modal = this.openCreateDialog(
      CorrespondentEditDialogComponent,
      $localize`correspondent`,
      newName
    )
    modal.componentInstance.succeeded
      .pipe(
        switchMap((newCorrespondent) => {
          return this.correspondentService
            .listAll()
            .pipe(
              map((correspondents) => ({ newCorrespondent, correspondents }))
            )
        })
      )
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(({ newCorrespondent, correspondents }) => {
        this.correspondents.set(correspondents.results)
        this.documentForm.get('correspondent').setValue(newCorrespondent.id)
        this.documentForm.get('correspondent').markAsDirty()
        if (this.suggestions()) {
          this.suggestions.set({
            ...this.suggestions(),
            suggested_correspondents: (
              this.suggestions().suggested_correspondents ?? []
            ).filter((c) => c !== newName),
          })
        }
      })
  }

  createStoragePath(newName: string) {
    const modal = this.openCreateDialog(
      StoragePathEditDialogComponent,
      $localize`storage path`,
      newName
    )
    modal.componentInstance.succeeded
      .pipe(
        switchMap((newStoragePath) => {
          return this.storagePathService
            .listAll()
            .pipe(map((storagePaths) => ({ newStoragePath, storagePaths })))
        })
      )
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(({ newStoragePath, storagePaths }) => {
        this.storagePaths.set(storagePaths.results)
        this.documentForm.get('storage_path').setValue(newStoragePath.id)
        this.documentForm.get('storage_path').markAsDirty()
      })
  }

  createDisabled(dataType: DataType) {
    switch (dataType) {
      case DataType.Correspondent:
        return !this.permissionsService.currentUserCan(
          PermissionAction.Add,
          PermissionType.Correspondent
        )
      case DataType.DocumentType:
        return !this.permissionsService.currentUserCan(
          PermissionAction.Add,
          PermissionType.DocumentType
        )
      case DataType.StoragePath:
        return !this.permissionsService.currentUserCan(
          PermissionAction.Add,
          PermissionType.StoragePath
        )
      case DataType.Tag:
        return !this.permissionsService.currentUserCan(
          PermissionAction.Add,
          PermissionType.Tag
        )
    }
  }

  discard() {
    this.documentsService
      .get(this.documentId(), this.selectedVersionId())
      .pipe(
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier)
      )
      .subscribe({
        next: (doc) => {
          this.closeIncomingUpdateModal()
          Object.assign(this.document(), doc)
          doc['permissions_form'] = {
            owner: doc.owner,
            set_permissions: doc.permissions,
          }
          this.title.set(doc.title)
          this.updateFormForCustomFields()
          this.documentForm.patchValue(doc)
          this.documentForm.markAsPristine()
          this.openDocumentService.setDirty(doc, false)
        },
        error: () => {
          this.router.navigate(['404'], {
            replaceUrl: true,
          })
        },
      })
  }

  private getChangedFields(): any {
    const changes = {
      id: this.document().id,
    }
    Object.keys(this.documentForm.controls).forEach((key) => {
      if (this.documentForm.get(key).dirty) {
        if (key === 'permissions_form') {
          changes['owner'] =
            this.documentForm.get('permissions_form').value['owner']
          changes['set_permissions'] =
            this.documentForm.get('permissions_form').value['set_permissions']
        } else {
          changes[key] = this.documentForm.get(key).value
        }
      }
    })
    return changes
  }

  save(close: boolean = false, savedCallback: () => void = null) {
    if (this.zoneOcrRunning()) return
    this.networkActive.set(true)
    ;(document.activeElement as HTMLElement)?.dispatchEvent(new Event('change'))
    this.documentsService
      .patch(this.getChangedFields(), this.selectedVersionId())
      .pipe(first())
      .subscribe({
        next: (docValues) => {
          this.closeIncomingUpdateModal()
          this.lastLocalSaveModified = docValues.modified ?? null
          // in case data changed while saving eg removing inbox_tags
          this.documentForm.patchValue(docValues)
          const newValues = Object.assign({}, this.documentForm.value)
          newValues.tags = [...docValues.tags]
          newValues.custom_fields = [...docValues.custom_fields]
          this.store.next(newValues)
          this.openDocumentService.setDirty(this.document(), false)
          this.openDocumentService.save()
          this.toastService.showSuccess(
            $localize`Document "${newValues.title}" saved successfully.`
          )
          this.networkActive.set(false)
          this.error.set(null)
          if (close) {
            this.pendingIncomingUpdate = null
            this.close(() =>
              this.openDocumentService.refreshDocument(this.documentId())
            )
          } else {
            this.openDocumentService.refreshDocument(this.documentId())
            this.flushPendingIncomingUpdate()
          }
          this.savedViewService.maybeRefreshDocumentCounts()
          savedCallback?.()
        },
        error: (error) => {
          this.networkActive.set(false)
          this.lastLocalSaveModified = null
          const canEdit =
            this.permissionsService.currentUserHasObjectPermissions(
              PermissionAction.Change,
              this.document()
            )
          if (!canEdit) {
            // document was 'given away'
            this.openDocumentService.setDirty(this.document(), false)
            this.toastService.showSuccess(
              $localize`Document "${this.document().title}" saved successfully.`
            )
            this.close()
          } else {
            this.error.set(error.error)
            this.toastService.showError(
              $localize`Error saving document "${this.document().title}"`,
              error
            )
          }
          this.flushPendingIncomingUpdate()
        },
      })
  }

  saveEditNext() {
    this.networkActive.set(true)
    this.store.next(this.documentForm.value)
    this.documentsService
      .patch(this.getChangedFields(), this.selectedVersionId())
      .pipe(
        switchMap((updateResult) => {
          this.savedViewService.maybeRefreshDocumentCounts()
          return this.documentListViewService.getNext(this.documentId()).pipe(
            map((nextDocId) => ({ nextDocId, updateResult })),
            takeUntil(this.unsubscribeNotifier)
          )
        })
      )
      .pipe(
        switchMap(({ nextDocId, updateResult }) => {
          if (nextDocId && updateResult) {
            this.openDocumentService.setDirty(this.document(), false)
            return this.openDocumentService
              .closeDocument(this.document())
              .pipe(
                map(
                  (closeResult) => ({ updateResult, nextDocId, closeResult }),
                  takeUntil(this.unsubscribeNotifier)
                )
              )
          }
        })
      )
      .pipe(first())
      .subscribe({
        next: ({ updateResult, nextDocId, closeResult }) => {
          this.closeIncomingUpdateModal()
          this.error.set(null)
          this.networkActive.set(false)
          this.pendingIncomingUpdate = null
          this.lastLocalSaveModified = null
          if (closeResult && updateResult && nextDocId) {
            this.router.navigate(['documents', nextDocId])
            this.titleInput?.focus()
          }
        },
        error: (error) => {
          this.networkActive.set(false)
          this.lastLocalSaveModified = null
          this.error.set(error.error)
          this.toastService.showError($localize`Error saving document`, error)
          this.flushPendingIncomingUpdate()
        },
      })
  }

  close(closedCallback: () => void = null) {
    this.openDocumentService
      .closeDocument(this.document())
      .pipe(first())
      .subscribe((closed) => {
        if (!closed) return
        if (closedCallback) closedCallback()
        if (
          this.componentRouterService.getComponentURLBefore() === 'dashboard'
        ) {
          // e.g. opened from a dashboard widget
          this.router.navigate(['dashboard'])
        } else if (this.documentListViewService.activeSavedViewId) {
          this.router.navigate([
            'view',
            this.documentListViewService.activeSavedViewId,
          ])
        } else if (this.componentRouterService.getComponentURLBefore()) {
          this.router.navigate([
            this.componentRouterService.getComponentURLBefore(),
          ])
        } else {
          this.router.navigate(['documents'])
        }
      })
  }

  delete() {
    let modal = this.modalService.open(ConfirmDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.title = $localize`Confirm`
    modal.componentInstance.messageBold = $localize`Do you really want to move the document "${this.document().title}" to the trash?`
    modal.componentInstance.message = $localize`Documents can be restored prior to permanent deletion.`
    modal.componentInstance.btnClass = 'btn-danger'
    modal.componentInstance.btnCaption = $localize`Move to trash`
    this.subscribeModalDelete(modal) // so can be re-subscribed if error
  }

  subscribeModalDelete(modal) {
    modal.componentInstance.confirmClicked
      .pipe(
        switchMap(() => {
          modal.componentInstance.buttonsEnabled.set(false)
          return this.documentsService.delete(this.document())
        })
      )
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe({
        next: () => {
          this.trashService.notifyMovedToTrash(
            $localize`Moved "${this.document().title}" to the trash`,
            [this.document().id]
          )
          modal.close()
          this.close()
        },
        error: (error) => {
          this.toastService.showError($localize`Error deleting document`, error)
          modal.componentInstance.buttonsEnabled.set(true)
          this.subscribeModalDelete(modal)
        },
      })
  }

  moreLike() {
    this.documentListViewService.quickFilter([
      {
        rule_type: FILTER_FULLTEXT_MORELIKE,
        value: this.documentId().toString(),
      },
    ])
  }

  reprocess() {
    let modal = this.modalService.open(ReprocessConfirmDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.title = $localize`Reprocess confirm`
    modal.componentInstance.messageBold = $localize`This operation will permanently recreate the archive file for this document.`
    modal.componentInstance.message = $localize`The archive file will be re-generated with the current settings.`
    modal.componentInstance.btnClass = 'btn-danger'
    modal.componentInstance.btnCaption = $localize`Proceed`
    modal.componentInstance.confirmClicked.subscribe(() => {
      modal.componentInstance.buttonsEnabled.set(false)
      this.documentsService
        .reprocessDocuments(
          { documents: [this.document().id] },
          modal.componentInstance.remoteOcr
        )
        .subscribe({
          next: ({ task_id }) => {
            this.taskNotifications.showQueued(
              task_id,
              $localize`Document reprocessing queued.`,
              { content: $localize`Document submitted for reprocessing.` }
            )
            if (modal) {
              modal.close()
            }
          },
          error: (error) => {
            if (modal) {
              modal.componentInstance.buttonsEnabled.set(true)
            }
            this.toastService.showError(
              $localize`Error executing operation`,
              error
            )
          },
        })
    })
  }

  runWorkflow() {
    const modal = this.modalService.open(RunWorkflowConfirmDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.title = $localize`Run workflow`
    modal.componentInstance.message = $localize`Run a workflow on "${this.document().title}".`
    modal.componentInstance.btnCaption = $localize`Run`
    modal.componentInstance.workflows = this.manualWorkflows()
    modal.componentInstance.singleDocument = true
    modal.componentInstance.force = true
    modal.componentInstance.confirmClicked.subscribe(() => {
      modal.componentInstance.buttonsEnabled.set(false)
      this.documentsService
        .bulkEdit({ documents: [this.document().id] }, 'run_workflow', {
          workflow: modal.componentInstance.workflowId,
          filter_documents: !modal.componentInstance.force,
        })
        .subscribe({
          next: ({ task_id }) => {
            this.taskNotifications.showQueued(
              task_id,
              $localize`Workflow queued.`,
              {
                content: $localize`Workflow completed.`,
              }
            )
            modal.close()
          },
          error: (error) => {
            modal.componentInstance.buttonsEnabled.set(true)
            this.toastService.showError(
              $localize`Error executing operation`,
              error
            )
          },
        })
    })
  }

  /** Runs every template that matches, confirming only over unsaved changes. */
  runZoneOcr() {
    if (this.networkActive()) return
    const documentId = this.documentId()
    const versionId = this.getSelectedNonLatestVersionId()
    if (!this.hasLocalEdits(this.document())) {
      this.executeZoneOcr(documentId, null, versionId)
      return
    }
    const modal = this.modalService.open(ConfirmDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.title = $localize`Run Zone OCR`
    modal.componentInstance.messageBold = $localize`You have unsaved changes.`
    modal.componentInstance.message = $localize`Running Zone OCR will discard them.`
    modal.componentInstance.btnClass = 'btn-warning'
    modal.componentInstance.btnCaption = $localize`Run Zone OCR`
    modal.componentInstance.confirmClicked
      .pipe(first(), takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        modal.close()
        if (this.documentId() === documentId && !this.networkActive()) {
          this.executeZoneOcr(documentId, null, versionId)
        }
      })
  }

  /** Opens the dialog to pick which template to run. */
  runZoneOcrWithOptions() {
    if (this.networkActive()) return
    const documentId = this.documentId()
    const versionId = this.getSelectedNonLatestVersionId()
    const modal = this.modalService.open(ZoneOcrConfirmDialogComponent, {
      backdrop: 'static',
    })
    const dialog = modal.componentInstance as ZoneOcrConfirmDialogComponent
    dialog.title = $localize`Run Zone OCR`
    dialog.btnCaption = $localize`Run Zone OCR`
    if (this.hasLocalEdits(this.document())) {
      dialog.messageBold = $localize`You have unsaved changes.`
      dialog.message = $localize`Running Zone OCR will discard them.`
      dialog.btnClass = 'btn-warning'
    } else {
      dialog.message = $localize`Fields filled by the template will be overwritten.`
    }
    dialog.confirmClicked
      .pipe(first(), takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        modal.close()
        if (this.documentId() === documentId && !this.networkActive()) {
          this.executeZoneOcr(documentId, dialog.template, versionId)
        }
      })
  }

  private executeZoneOcr(
    documentId: number,
    templateId: number | null,
    versionId: number | null
  ) {
    this.zoneOcrRunning.set(true)
    this.networkActive.set(true)
    this.documentsService
      .runZoneOcr(documentId, templateId, versionId)
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe({
        next: (response) => {
          if (response.result === 'skipped') {
            this.finishZoneOcr()
            this.toastService.showInfo(
              $localize`No OCR template applies to this document. Templates must match and be visible to its owner, or choose one with the button next to Run Zone OCR.`,
              10000
            )
            return
          }
          this.taskNotifications.showQueued(
            response.task_id,
            $localize`Zone OCR queued.`,
            { content: $localize`Zone OCR completed.` }
          )
          if (
            this.documentId() === documentId &&
            this.hasLocalEdits(this.document())
          ) {
            this.docChangeNotifier.next(documentId)
            this.loadDocument(documentId, true, () => this.finishZoneOcr())
          } else {
            this.finishZoneOcr()
          }
        },
        error: (error) => {
          this.finishZoneOcr()
          this.toastService.showError($localize`Error running zone OCR.`, error)
        },
      })
  }

  private finishZoneOcr() {
    this.zoneOcrRunning.set(false)
    this.networkActive.set(false)
    this.flushPendingIncomingUpdate()
  }

  protected getSelectedNonLatestVersionId(): number | null {
    const versions = this.document()?.versions ?? []
    if (!versions.length || !this.selectedVersionId()) {
      return null
    }
    // The API returns versions newest first
    const latestVersionId = versions[0].id
    return this.selectedVersionId() === latestVersionId
      ? null
      : this.selectedVersionId()
  }

  download(original: boolean = false) {
    this.downloading.set(true)
    const selectedVersionId = this.getSelectedNonLatestVersionId()
    const downloadUrl = this.documentsService.getDownloadUrl(
      this.documentId(),
      original,
      selectedVersionId,
      this.useFormattedFilename
    )
    this.http
      .get(downloadUrl, { observe: 'response', responseType: 'blob' })
      .subscribe({
        next: (response: HttpResponse<Blob>) => {
          const contentDisposition = response.headers.get('Content-Disposition')
          const filename =
            getFilenameFromContentDisposition(contentDisposition) ||
            this.document().title
          const blob = new Blob([response.body], {
            type: response.body.type,
          })
          this.downloading.set(false)
          const file = new File([blob], filename, {
            type: response.body.type,
          })
          if (
            !this.deviceDetectorService.isDesktop() &&
            navigator.canShare &&
            navigator.canShare({ files: [file] })
          ) {
            navigator.share({
              files: [file],
            })
          } else {
            const url = URL.createObjectURL(blob)
            const a = document.createElement('a')
            a.href = url
            a.download = filename
            a.click()
            URL.revokeObjectURL(url)
          }
        },
        error: (error) => {
          this.downloading.set(false)
          this.toastService.showError(
            $localize`Error downloading document`,
            error
          )
        },
      })
  }

  hasNext() {
    return this.documentListViewService.hasNext(this.documentId())
  }

  hasPrevious() {
    return this.documentListViewService.hasPrevious(this.documentId())
  }

  nextDoc() {
    this.documentListViewService
      .getNext(this.document().id)
      .subscribe((nextDocId: number) => {
        this.router.navigate(['documents', nextDocId])
      })
  }

  previousDoc() {
    this.documentListViewService
      .getPrevious(this.document().id)
      .subscribe((prevDocId: number) => {
        this.router.navigate(['documents', prevDocId])
      })
  }

  pdfPreviewLoaded(pdf: PngxPdfDocumentProxy) {
    this.previewNumPages.set(pdf.numPages)
    this.pdfPreviewFailed.set(false)
    if (this.password) this.requiresPassword = false
    this.previewLoaded.set(true)
  }

  onError(error: unknown) {
    this.requiresPassword =
      error instanceof Error && error.name === 'PasswordException'
    this.pdfPreviewFailed.set(!this.requiresPassword)
    this.previewLoaded.set(true)
  }

  onPasswordKeyUp(event: KeyboardEvent) {
    if ('Enter' == event.key) {
      this.password = (event.target as HTMLInputElement).value
      this.updatePdfSource()
    }
  }

  setZoom(setting: PdfZoomScale | PdfZoomLevel) {
    if (
      setting === PdfZoomScale.PageFit ||
      setting === PdfZoomScale.PageWidth
    ) {
      this.previewZoomScale.set(setting)
      this.previewZoomSetting.set(PdfZoomLevel.One)
      return
    }
    this.previewZoomSetting.set(setting)
    this.previewZoomScale.set(PdfZoomScale.PageWidth)
  }

  get zoomSettings() {
    return [PdfZoomScale.PageFit, ...Object.values(PdfZoomLevel)]
  }

  get currentZoom() {
    if (this.previewZoomScale() === PdfZoomScale.PageFit) {
      return PdfZoomScale.PageFit
    }
    return this.previewZoomSetting()
  }

  getZoomSettingTitle(setting: PdfZoomScale | PdfZoomLevel): string {
    switch (setting) {
      case PdfZoomScale.PageFit:
        return $localize`Page Fit`
      default:
        return `${parseFloat(setting) * 100}%`
    }
  }

  increaseZoom(): void {
    const zoomLevels = Object.values(PdfZoomLevel)
    let currentIndex = zoomLevels.indexOf(this.previewZoomSetting())
    if (this.previewZoomScale() === PdfZoomScale.PageFit) {
      currentIndex = zoomLevels.indexOf(PdfZoomLevel.One)
    }
    this.previewZoomScale.set(PdfZoomScale.PageWidth)
    this.previewZoomSetting.set(
      zoomLevels[Math.min(zoomLevels.length - 1, currentIndex + 1)]
    )
  }

  decreaseZoom(): void {
    const zoomLevels = Object.values(PdfZoomLevel)
    let currentIndex = zoomLevels.indexOf(this.previewZoomSetting())
    if (this.previewZoomScale() === PdfZoomScale.PageFit) {
      currentIndex = zoomLevels.indexOf(PdfZoomLevel.ThreeQuarters)
    }
    this.previewZoomScale.set(PdfZoomScale.PageWidth)
    this.previewZoomSetting.set(zoomLevels[Math.max(0, currentIndex - 1)])
  }

  get showPermissions(): boolean {
    return (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.User
      ) && this.userIsOwner
    )
  }

  get notesEnabled(): boolean {
    return (
      this.settings.get(SETTINGS_KEYS.NOTES_ENABLED) &&
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.Note
      )
    )
  }

  get historyEnabled(): boolean {
    return (
      this.settings.get(SETTINGS_KEYS.AUDITLOG_ENABLED) &&
      this.userIsOwner &&
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.History
      )
    )
  }

  notesUpdated(notes: DocumentNote[]) {
    this.document().notes = notes
    this.openDocumentService.refreshDocument(this.documentId())
    this.savedViewService.maybeRefreshDocumentCounts()
  }

  get userIsOwner(): boolean {
    let doc: Document = { ...this.document() }
    // dont disable while editing
    if (
      this.document() &&
      this.store?.value.permissions_form?.hasOwnProperty('owner')
    ) {
      doc.owner = this.store.value.permissions_form.owner
    }
    return (
      !this.document() || this.permissionsService.currentUserOwnsObject(doc)
    )
  }

  get userCanEdit(): boolean {
    let doc: Document = { ...this.document() }
    // dont disable while editing
    if (
      this.document() &&
      this.store?.value.permissions_form?.hasOwnProperty('owner')
    ) {
      doc.owner = this.store.value.permissions_form.owner
    }
    return !this.document() || this.userCanEditDoc(doc)
  }

  private userCanEditDoc(doc: Document): boolean {
    return (
      this.permissionsService.currentUserCan(
        PermissionAction.Change,
        PermissionType.Document
      ) &&
      this.permissionsService.currentUserHasObjectPermissions(
        PermissionAction.Change,
        doc
      )
    )
  }

  get userCanAdd(): boolean {
    return this.permissionsService.currentUserCan(
      PermissionAction.Add,
      PermissionType.Document
    )
  }

  filterDocuments(items: ObjectWithId[] | NgbDateStruct[], type?: DataType) {
    const filterRules: FilterRule[] = items.flatMap((i) => {
      if (i.hasOwnProperty('year')) {
        const isoDateAdapter = new ISODateAdapter()
        const dateAfter: Date = new Date(isoDateAdapter.toModel(i))
        dateAfter.setDate(dateAfter.getDate() - 1)
        const dateBefore: Date = new Date(isoDateAdapter.toModel(i))
        dateBefore.setDate(dateBefore.getDate() + 1)
        // Created Date
        return [
          {
            rule_type: FILTER_CREATED_AFTER,
            value: dateAfter.toISOString().substring(0, 10),
          },
          {
            rule_type: FILTER_CREATED_BEFORE,
            value: dateBefore.toISOString().substring(0, 10),
          },
        ]
      }
      switch (type) {
        case DataType.Correspondent:
          return {
            rule_type: FILTER_CORRESPONDENT,
            value: (i as Correspondent).id.toString(),
          }
        case DataType.DocumentType:
          return {
            rule_type: FILTER_DOCUMENT_TYPE,
            value: (i as DocumentType).id.toString(),
          }
        case DataType.StoragePath:
          return {
            rule_type: FILTER_STORAGE_PATH,
            value: (i as StoragePath).id.toString(),
          }
        case DataType.Tag:
          return {
            rule_type: FILTER_HAS_TAGS_ALL,
            value: (i as Tag).id.toString(),
          }
      }
    })

    this.documentListViewService.quickFilter(filterRules)
  }

  private getCustomFields() {
    this.customFieldsService
      .listAll()
      .pipe(first(), takeUntil(this.unsubscribeNotifier))
      .subscribe((result) => this.customFields.set(result.results))
  }

  public refreshCustomFields() {
    this.customFieldsService.clearCache()
    this.getCustomFields()
  }

  public getCustomFieldFromInstance(
    instance: CustomFieldInstance
  ): CustomField {
    return this.customFields()?.find((f) => f.id === instance.field)
  }

  get customFieldSuggestions() {
    const attached = new Map<number, CustomFieldSuggestion>()
    const newFields: CustomField[] = []
    const suggestions = this.suggestions()?.custom_fields
    if (suggestions && this.userCanEdit) {
      const values = new Map(
        this.customFieldFormFields.controls.map(({ value }) => [
          value.field,
          value.value,
        ])
      )
      for (const field of this.customFields() ?? []) {
        const suggestion = suggestions[field.id]
        if (!suggestion) continue
        if (!values.has(field.id)) {
          newFields.push(field)
        } else if (
          values.get(field.id) == null ||
          values.get(field.id) === ''
        ) {
          attached.set(field.id, suggestion)
        }
      }
    }
    return { attached, newFields }
  }

  acceptFieldSuggestion(fieldId: number) {
    const suggestion = this.customFieldSuggestions.attached.get(fieldId)
    if (!suggestion) return
    const control = this.customFieldFormFields.controls
      .find((group) => group.value.field === fieldId)
      .get('value')
    control.markAsDirty()
    control.setValue(suggestion.value)
  }

  public getCustomFieldError(index: number) {
    const fieldError = this.error()?.custom_fields?.[index]
    return fieldError?.['non_field_errors'] ?? fieldError?.['value']
  }

  private customFieldGroup(field: number, value: CustomFieldInstance['value']) {
    return new FormGroup({
      field: new FormControl(field),
      value: new FormControl(value),
    })
  }

  private updateFormForCustomFields() {
    this.customFieldFormFields.clear({ emitEvent: false })
    this.document().custom_fields?.forEach(({ field, value }) => {
      this.customFieldFormFields.push(this.customFieldGroup(field, value), {
        emitEvent: false,
      })
    })
  }

  public addField(field: CustomField, value: string | number = null) {
    const fields = this.customFieldFormFields
    if (
      !this.userCanEdit ||
      fields.controls.some((c) => c.value.field === field.id)
    )
      return
    fields.markAsDirty()
    fields.push(this.customFieldGroup(field.id, value))
  }

  public removeField(fieldInstance: CustomFieldInstance) {
    const fields = this.customFieldFormFields
    const index = fields.controls.findIndex(
      (group) => group.value.field === fieldInstance.field
    )
    if (index < 0) return
    fields.markAsDirty()
    fields.removeAt(index)
  }

  editPdf() {
    let modal = this.modalService.open(PDFEditorComponent, {
      backdrop: 'static',
      size: 'xl',
      scrollable: true,
    })
    const sourceDocumentId = this.selectedVersionId() ?? this.document().id
    modal.componentInstance.title = $localize`PDF Editor`
    modal.componentInstance.btnCaption = $localize`Proceed`
    modal.componentInstance.documentID.set(this.document().id)
    modal.componentInstance.versionID.set(sourceDocumentId)
    modal.componentInstance.confirmClicked
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        modal.componentInstance.buttonsEnabled.set(false)
        this.documentsService
          .editPdfDocuments([sourceDocumentId], {
            operations: modal.componentInstance.getOperations(),
            delete_original: modal.componentInstance.deleteOriginal,
            update_document:
              modal.componentInstance.editMode == PdfEditorEditMode.Update,
            include_metadata: modal.componentInstance.includeMetadata,
            source_mode: BulkEditSourceMode.EXPLICIT_SELECTION,
          })
          .pipe(first(), takeUntil(this.unsubscribeNotifier))
          .subscribe({
            next: ({ task_id }) => {
              this.taskNotifications.showQueued(
                task_id,
                $localize`PDF edit queued.`,
                {
                  content: $localize`PDF edit submitted for processing.`,
                }
              )
              modal.close()
            },
            error: (error) => {
              if (modal) {
                modal.componentInstance.buttonsEnabled.set(true)
              }
              this.toastService.showError(
                $localize`Error executing PDF edit operation`,
                error
              )
            },
          })
      })
  }

  removePassword() {
    if (this.requiresPassword || !this.password) {
      this.toastService.showError(
        $localize`Please enter the current password before attempting to remove it.`
      )
      return
    }
    const modal = this.modalService.open(
      PasswordRemovalConfirmDialogComponent,
      {
        backdrop: 'static',
      }
    )
    modal.componentInstance.title = $localize`Remove password protection`
    modal.componentInstance.message = $localize`Create an unprotected copy or replace the existing file.`
    modal.componentInstance.btnCaption = $localize`Start`

    modal.componentInstance.confirmClicked
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe(() => {
        const sourceDocumentId = this.selectedVersionId() ?? this.document().id
        const dialog =
          modal.componentInstance as PasswordRemovalConfirmDialogComponent
        dialog.buttonsEnabled.set(false)
        this.networkActive.set(true)
        this.documentsService
          .removePasswordDocuments([sourceDocumentId], {
            password: this.password,
            update_document: dialog.updateDocument,
            include_metadata: dialog.includeMetadata,
            delete_original: dialog.deleteOriginal,
            source_mode: BulkEditSourceMode.EXPLICIT_SELECTION,
          })
          .pipe(first(), takeUntil(this.unsubscribeNotifier))
          .subscribe({
            next: ({ task_id }) => {
              this.taskNotifications.showQueued(
                task_id,
                $localize`Password removal queued.`,
                {
                  content: $localize`Password removal submitted for processing.`,
                }
              )
              this.networkActive.set(false)
              modal.close()
            },
            error: (error) => {
              dialog.buttonsEnabled.set(true)
              this.networkActive.set(false)
              this.toastService.showError(
                $localize`Error executing password removal operation`,
                error
              )
            },
          })
      })
  }

  printDocument() {
    this.cleanupPrintDocument()
    const selectedVersionId = this.getSelectedNonLatestVersionId()
    const printUrl = this.documentsService.getDownloadUrl(
      this.document().id,
      false,
      selectedVersionId
    )
    this.http
      .get(printUrl, { responseType: 'blob' })
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe({
        next: (blob) => {
          const blobUrl = URL.createObjectURL(blob)
          const iframe = document.createElement('iframe')
          this.printIframe = iframe
          this.printBlobUrl = blobUrl
          iframe.style.position = 'fixed'
          iframe.style.right = '0'
          iframe.style.bottom = '0'
          iframe.style.width = '0'
          iframe.style.height = '0'
          iframe.style.border = '0'
          iframe.style.visibility = 'hidden'
          iframe.src = blobUrl
          document.body.appendChild(iframe)
          iframe.onload = () => {
            timer(0).subscribe(() => {
              try {
                iframe.contentWindow.focus()
                iframe.contentWindow.print()
                iframe.contentWindow.onafterprint = () => {
                  this.cleanupPrintDocument()
                }
              } catch (err) {
                // FF throws cross-origin error on onafterprint
                const isCrossOriginAfterPrintError =
                  err instanceof DOMException &&
                  err.message.includes('onafterprint')
                // FF throws here while print preview is still reading the iframe
                // so keep it alive until the next print or teardown
                if (!isCrossOriginAfterPrintError) {
                  this.toastService.showError($localize`Print failed.`, err)
                  timer(100).subscribe(() => this.cleanupPrintDocument())
                }
              }
            })
          }
        },
        error: () => {
          this.toastService.showError(
            $localize`Error loading document for printing.`
          )
        },
      })
  }

  private cleanupPrintDocument() {
    if (this.printIframe) this.printIframe.remove()
    this.printIframe = null
    if (this.printBlobUrl) {
      URL.revokeObjectURL(this.printBlobUrl)
      this.printBlobUrl = null
    }
  }

  public openShareLinks() {
    const modal = this.modalService.open(ShareLinksDialogComponent)
    modal.componentInstance.documentId.set(
      this.selectedVersionId() ?? this.document().id
    )
    modal.componentInstance.hasArchiveVersion.set(
      this.metadata()?.has_archive_version ??
        !!this.document()?.archived_file_name
    )
  }

  get emailEnabled(): boolean {
    return this.settings.get(SETTINGS_KEYS.EMAIL_ENABLED)
  }

  public openEmailDocument() {
    const modal = this.modalService.open(EmailDocumentDialogComponent, {
      backdrop: 'static',
    })
    modal.componentInstance.documentIds.set([
      this.selectedVersionId() ?? this.document().id,
    ])
    modal.componentInstance.hasArchiveVersion.set(
      this.metadata()?.has_archive_version ??
        !!this.document()?.archived_file_name
    )
  }

  private tryRenderTiff() {
    this.http
      .get(this.previewUrl(), { responseType: 'arraybuffer' })
      .pipe(
        first(),
        takeUntil(this.unsubscribeNotifier),
        takeUntil(this.docChangeNotifier)
      )
      .subscribe({
        next: (res) => {
          /* istanbul ignore next */
          try {
            // See UTIF.js > _imgLoaded
            const tiffIfds: any[] = UTIF.decode(res)
            var vsns = tiffIfds,
              ma = 0,
              page = vsns[0]
            if (tiffIfds[0].subIFD) vsns = vsns.concat(tiffIfds[0].subIFD)
            for (var i = 0; i < vsns.length; i++) {
              var img = vsns[i]
              if (img['t258'] == null || img['t258'].length < 3) continue
              var ar = img['t256'] * img['t257']
              if (ar > ma) {
                ma = ar
                page = img
              }
            }
            UTIF.decodeImage(res, page, tiffIfds)
            const rgba = UTIF.toRGBA8(page)
            const { width: w, height: h } = page
            var cnv = document.createElement('canvas')
            cnv.width = w
            cnv.height = h
            var ctx = cnv.getContext('2d'),
              imgd = ctx.createImageData(w, h)
            for (var i = 0; i < rgba.length; i++) imgd.data[i] = rgba[i]
            ctx.putImageData(imgd, 0, 0)
            this.tiffURL.set(cnv.toDataURL())
          } catch (err) {
            this.tiffError.set(
              $localize`An error occurred loading tiff: ${err.toString()}`
            )
          }
        },
        error: (err) => {
          this.tiffError.set(
            $localize`An error occurred loading tiff: ${err.toString()}`
          )
        },
      })
  }
}
