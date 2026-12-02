import { HttpClient } from '@angular/common/http'
import {
  DOCUMENT,
  EventEmitter,
  Signal,
  computed,
  inject,
  Injectable,
  LOCALE_ID,
  Renderer2,
  RendererFactory2,
  signal,
} from '@angular/core'
import { Meta } from '@angular/platform-browser'
import { CookieService } from 'ngx-cookie-service'
import { catchError, first, Observable, of, tap } from 'rxjs'
import {
  BRIGHTNESS,
  estimateBrightnessForColor,
  hexToHsl,
} from 'src/app/utils/color'
import { DEFAULT_APP_TITLE, environment } from 'src/environments/environment'
import { compareVersions } from 'src/app/utils/version'
import { DEFAULT_DISPLAY_FIELDS, DisplayField } from '../data/document'
import { RemoteOCRModeConfig } from '../data/paperless-config'
import { SavedView } from '../data/saved-view'
import {
  HideableSidebarItemID,
  PAPERLESS_GREEN_HEX,
  SETTINGS,
  SETTINGS_KEYS,
  UiSettings,
} from '../data/ui-settings'
import { User } from '../data/user'
import {
  PermissionAction,
  PermissionsService,
  PermissionType,
} from './permissions.service'
import { CustomFieldsService } from './rest/custom-fields.service'
import { ToastService } from './toast.service'

export interface LanguageOption {
  code: string
  name: string
  englishName?: string

  /**
   * A date format string for use by the date selectors. MUST contain 'yyyy', 'mm' and 'dd'.
   */
  dateInputFormat?: string
}

const LANGUAGE_OPTIONS = [
  {
    code: 'en-us',
    name: $localize`English (US)`,
    englishName: 'English (US)',
    dateInputFormat: 'mm/dd/yyyy',
  },
  {
    code: 'af-za',
    name: $localize`Afrikaans`,
    englishName: 'Afrikaans',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'ar-ar',
    name: $localize`Arabic`,
    englishName: 'Arabic',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'be-by',
    name: $localize`Belarusian`,
    englishName: 'Belarusian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'bg-bg',
    name: $localize`Bulgarian`,
    englishName: 'Bulgarian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'ca-es',
    name: $localize`Catalan`,
    englishName: 'Catalan',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'cs-cz',
    name: $localize`Czech`,
    englishName: 'Czech',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'da-dk',
    name: $localize`Danish`,
    englishName: 'Danish',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'de-de',
    name: $localize`German`,
    englishName: 'German',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'el-gr',
    name: $localize`Greek`,
    englishName: 'Greek',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'en-gb',
    name: $localize`English (GB)`,
    englishName: 'English (GB)',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'es-es',
    name: $localize`Spanish`,
    englishName: 'Spanish',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'fi-fi',
    name: $localize`Finnish`,
    englishName: 'Finnish',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'fr-fr',
    name: $localize`French`,
    englishName: 'French',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'hr-hr',
    name: $localize`Croatian`,
    englishName: 'Croatian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'hu-hu',
    name: $localize`Hungarian`,
    englishName: 'Hungarian',
    dateInputFormat: 'yyyy.mm.dd',
  },
  {
    code: 'id-id',
    name: $localize`Indonesian`,
    englishName: 'Indonesian',
    dateInputFormat: 'dd-mm-yyyy',
  },
  {
    code: 'it-it',
    name: $localize`Italian`,
    englishName: 'Italian',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'ja-jp',
    name: $localize`Japanese`,
    englishName: 'Japanese',
    dateInputFormat: 'yyyy/mm/dd',
  },
  {
    code: 'ko-kr',
    name: $localize`Korean`,
    englishName: 'Korean',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'lb-lu',
    name: $localize`Luxembourgish`,
    englishName: 'Luxembourgish',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'nl-nl',
    name: $localize`Dutch`,
    englishName: 'Dutch',
    dateInputFormat: 'dd-mm-yyyy',
  },
  {
    code: 'no-no',
    name: $localize`Norwegian`,
    englishName: 'Norwegian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'fa-ir',
    name: $localize`Persian`,
    englishName: 'Persian',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'pl-pl',
    name: $localize`Polish`,
    englishName: 'Polish',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'pt-br',
    name: $localize`Portuguese (Brazil)`,
    englishName: 'Portuguese (Brazil)',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'pt-pt',
    name: $localize`Portuguese`,
    englishName: 'Portuguese',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'ro-ro',
    name: $localize`Romanian`,
    englishName: 'Romanian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'ru-ru',
    name: $localize`Russian`,
    englishName: 'Russian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'sk-sk',
    name: $localize`Slovak`,
    englishName: 'Slovak',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'sl-si',
    name: $localize`Slovenian`,
    englishName: 'Slovenian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'sr-cs',
    name: $localize`Serbian`,
    englishName: 'Serbian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'sv-se',
    name: $localize`Swedish`,
    englishName: 'Swedish',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'tr-tr',
    name: $localize`Turkish`,
    englishName: 'Turkish',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'uk-ua',
    name: $localize`Ukrainian`,
    englishName: 'Ukrainian',
    dateInputFormat: 'dd.mm.yyyy',
  },
  {
    code: 'vi-vn',
    name: $localize`Vietnamese`,
    englishName: 'Vietnamese',
    dateInputFormat: 'dd/mm/yyyy',
  },
  {
    code: 'zh-cn',
    name: $localize`Chinese Simplified`,
    englishName: 'Chinese Simplified',
    dateInputFormat: 'yyyy-mm-dd',
  },
  {
    code: 'zh-tw',
    name: $localize`Chinese Traditional`,
    englishName: 'Chinese Traditional',
    dateInputFormat: 'yyyy/mm/dd',
  },
]

const ISO_LANGUAGE_OPTION: LanguageOption = {
  code: 'iso-8601',
  name: $localize`ISO 8601`,
  dateInputFormat: 'yyyy-mm-dd',
}

const UNSAFE_OBJECT_KEYS = new Set(['__proto__', 'prototype', 'constructor'])

@Injectable({
  providedIn: 'root',
})
export class SettingsService {
  private document = inject(DOCUMENT)
  private cookieService = inject(CookieService)
  private meta = inject(Meta)
  private localeId = inject(LOCALE_ID)
  protected http = inject(HttpClient)
  private toastService = inject(ToastService)
  private permissionsService = inject(PermissionsService)
  private customFieldsService = inject(CustomFieldsService)

  protected baseUrl: string = environment.apiBaseUrl + 'ui_settings/'

  private settings: Record<string, any> = {}
  private readonly settingsVersion = signal(0)
  private readonly settingSignals = new Map<string, Signal<unknown>>()
  readonly currentUser = signal<User>(undefined)

  public settingsSaved: EventEmitter<any> = new EventEmitter()

  private _renderer: Renderer2
  public get renderer(): Renderer2 {
    return this._renderer
  }

  readonly dashboardIsEmpty = signal(false)
  readonly globalDropzoneEnabled = signal(true)
  readonly globalDropzoneActive = signal(false)
  readonly organizingSidebarSavedViews = signal(false)
  readonly sidebarHiddenItemsEditing = signal<HideableSidebarItemID[] | null>(
    null
  )
  readonly organizingSidebarItems = computed(
    () => this.sidebarHiddenItemsEditing() !== null
  )
  readonly sidebarHiddenItemsEditingChanged = new EventEmitter<
    HideableSidebarItemID[]
  >()
  readonly hiddenSidebarItems = this.getSignal<HideableSidebarItemID[]>(
    SETTINGS_KEYS.SIDEBAR_HIDDEN_ITEMS
  )

  /**
   * The last version the user saw release notes for, if the running
   * version is newer, or null.
   */
  readonly unseenReleasesSince = computed<string | null>(() => {
    this.settingsVersion()
    const currentVersion = this.get(SETTINGS_KEYS.VERSION)
    const lastSeen = this.get(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION)
    if (!currentVersion || !lastSeen) return null
    return compareVersions(currentVersion, lastSeen) > 0 ? lastSeen : null
  })

  readonly allDisplayFields = signal<Array<{ id: DisplayField; name: string }>>(
    DEFAULT_DISPLAY_FIELDS
  )
  public displayFieldsInit: EventEmitter<boolean> = new EventEmitter()

  constructor() {
    const rendererFactory = inject(RendererFactory2)

    this._renderer = rendererFactory.createRenderer(null, null)
  }

  private isSafeObjectKey(key: string): boolean {
    return !UNSAFE_OBJECT_KEYS.has(key)
  }

  private assignSafeSettings(source: Record<string, any>) {
    if (!source || typeof source !== 'object' || Array.isArray(source)) {
      return
    }

    for (const key of Object.keys(source)) {
      if (!this.isSafeObjectKey(key)) continue
      this.settings[key] = source[key]
    }
    this.settingsVersion.update((version) => version + 1)
  }

  // this is called by the app initializer in app.module
  public initializeSettings(): Observable<UiSettings> {
    return this.http.get<UiSettings>(this.baseUrl).pipe(
      first(),
      catchError((error) => {
        setTimeout(() => {
          this.toastService.showError('Error loading settings', error)
        }, 500)
        return of({
          settings: {
            documentListSize: 10,
            update_checking: { backend_setting: 'default' },
          },
          user: {},
          permissions: [],
        })
      }),
      tap((uisettings) => {
        this.assignSafeSettings(uisettings.settings)
        environment.appTitle =
          this.get(SETTINGS_KEYS.APP_TITLE) || DEFAULT_APP_TITLE
        this.maybeMigrateSettings()
        // to update lang cookie
        if (this.settings['language']?.length)
          this.setLanguage(this.settings['language'])
        this.currentUser.set(uisettings.user)
        this.permissionsService.initialize(
          uisettings.permissions,
          this.currentUser()
        )
        this.maybeSeedLastSeenVersion()

        this.initializeDisplayFields()
      })
    )
  }

  public initializeDisplayFields() {
    const displayFields = DEFAULT_DISPLAY_FIELDS?.map((field) => {
      if (
        field.id === DisplayField.NOTES &&
        !this.get(SETTINGS_KEYS.NOTES_ENABLED)
      ) {
        return null
      }

      if (
        [
          DisplayField.TITLE,
          DisplayField.CREATED,
          DisplayField.ADDED,
          DisplayField.ASN,
          DisplayField.PAGE_COUNT,
          DisplayField.SHARED,
        ].includes(field.id)
      ) {
        return field
      }

      let type: PermissionType = Object.values(PermissionType).find((t) =>
        t.includes(field.id)
      )
      if (field.id === DisplayField.OWNER) {
        type = PermissionType.User
      }
      return this.permissionsService.currentUserCan(PermissionAction.View, type)
        ? field
        : null
    }).filter(Boolean)

    this.allDisplayFields.set(displayFields)

    if (
      this.permissionsService.currentUserCan(
        PermissionAction.View,
        PermissionType.CustomField
      )
    ) {
      this.customFieldsService.listAll().subscribe((r) => {
        this.allDisplayFields.set(
          displayFields.concat(
            r.results.map((field) => {
              return {
                id: `${DisplayField.CUSTOM_FIELD}${field.id}` as any,
                name: field.name,
              }
            })
          )
        )
        this.displayFieldsInit.emit(true)
      })
    } else {
      this.displayFieldsInit.emit(true)
    }
  }

  get displayName(): string {
    return (
      this.currentUser()?.first_name ??
      this.currentUser()?.username ??
      ''
    ).trim()
  }

  public updateAppearanceSettings(
    darkModeUseSystem = null,
    darkModeEnabled = null,
    themeColor = null
  ): void {
    darkModeUseSystem ??= this.get(SETTINGS_KEYS.DARK_MODE_USE_SYSTEM)
    darkModeEnabled ??= this.get(SETTINGS_KEYS.DARK_MODE_ENABLED)
    themeColor ??= this.get(SETTINGS_KEYS.THEME_COLOR)

    if (darkModeUseSystem) {
      this._renderer.setAttribute(
        this.document.documentElement,
        'data-bs-theme',
        'auto'
      )
    } else {
      this._renderer.setAttribute(
        this.document.documentElement,
        'data-bs-theme',
        darkModeEnabled ? 'dark' : 'light'
      )
    }

    if (themeColor?.length) {
      const hsl = hexToHsl(themeColor)
      const bgBrightnessEstimate = estimateBrightnessForColor(themeColor)

      if (bgBrightnessEstimate == BRIGHTNESS.DARK) {
        this._renderer.addClass(this.document.body, 'primary-dark')
        this._renderer.removeClass(this.document.body, 'primary-light')
      } else {
        this._renderer.addClass(this.document.body, 'primary-light')
        this._renderer.removeClass(this.document.body, 'primary-dark')
      }
      document.documentElement.style.setProperty(
        '--pngx-primary',
        `${+hsl.h * 360},${hsl.s * 100}%`
      )
      document.documentElement.style.setProperty(
        '--pngx-primary-lightness',
        `${hsl.l * 100}%`
      )
    } else {
      this._renderer.removeClass(this.document.body, 'primary-dark')
      this._renderer.removeClass(this.document.body, 'primary-light')
      document.documentElement.style.removeProperty('--pngx-primary')
      document.documentElement.style.removeProperty('--pngx-primary-lightness')
    }

    this.meta.updateTag({
      name: 'theme-color',
      content: themeColor?.length ? themeColor : PAPERLESS_GREEN_HEX,
    })
  }

  getLanguageOptions(): LanguageOption[] {
    // Sort languages by localized name at runtime
    return LANGUAGE_OPTIONS.sort((a, b) => {
      return a.name < b.name ? -1 : 1
    })
  }

  getDateLocaleOptions(): LanguageOption[] {
    return [ISO_LANGUAGE_OPTION].concat(this.getLanguageOptions())
  }

  private getLanguageCookieName() {
    let prefix = ''
    if (this.meta.getTag('name=cookie_prefix')) {
      prefix = this.meta.getTag('name=cookie_prefix').content
    }
    return `${prefix || ''}django_language`
  }

  getLanguage(): string {
    return this.get(SETTINGS_KEYS.LANGUAGE)
  }

  setLanguage(language: string) {
    this.set(SETTINGS_KEYS.LANGUAGE, language)
    if (language?.length) {
      // for Django
      this.cookieService.set(this.getLanguageCookieName(), language)
    } else {
      this.cookieService.delete(this.getLanguageCookieName())
    }
  }

  getLocalizedDateInputFormat(): string {
    let dateLocale =
      this.get(SETTINGS_KEYS.DATE_LOCALE) ||
      this.getLanguage() ||
      this.localeId.toLowerCase()
    return (
      this.getDateLocaleOptions().find((o) => o.code == dateLocale)
        ?.dateInputFormat || 'yyyy-mm-dd'
    )
  }

  private getSettingRawValue(key: string): any {
    let value = undefined
    // parse key:key:key into nested object
    const keys = key.replace('general-settings:', '').split(':')
    let settingObj = this.settings
    keys.forEach((keyPart, index) => {
      keyPart = keyPart.replace(/-/g, '_')
      if (
        !this.isSafeObjectKey(keyPart) ||
        !Object.prototype.hasOwnProperty.call(settingObj, keyPart)
      )
        return
      if (index == keys.length - 1) value = settingObj[keyPart]
      else settingObj = settingObj[keyPart]
    })
    return value
  }

  get(key: string): any {
    let setting = SETTINGS.find((s) => s.key == key)

    if (!setting) {
      return undefined
    }

    let value = this.getSettingRawValue(key)

    // special case to fallback
    if (key === SETTINGS_KEYS.DEFAULT_PERMS_OWNER && value === undefined) {
      return this.currentUser()?.id
    }

    if (value !== undefined) {
      if (value === null) {
        return null
      }
      switch (setting.type) {
        case 'boolean':
          return JSON.parse(value)
        case 'number':
          return +value
        case 'string':
          return value
        default:
          return value
      }
    } else {
      return setting.default
    }
  }

  getSignal<T = any>(key: string): Signal<T> {
    let settingSignal = this.settingSignals.get(key)
    if (!settingSignal) {
      settingSignal = computed(() => {
        this.settingsVersion()
        return this.get(key)
      })
      this.settingSignals.set(key, settingSignal)
    }
    return settingSignal as Signal<T>
  }

  set(key: string, value: any) {
    // parse key:key:key into nested object
    let settingObj = this.settings
    const keys = key.replace('general-settings:', '').split(':')
    keys.forEach((keyPart, index) => {
      keyPart = keyPart.replace(/-/g, '_')
      if (!this.isSafeObjectKey(keyPart)) return
      if (!Object.prototype.hasOwnProperty.call(settingObj, keyPart))
        settingObj[keyPart] = {}
      if (index == keys.length - 1) settingObj[keyPart] = value
      else settingObj = settingObj[keyPart]
    })
    this.settingsVersion.update((version) => version + 1)
  }

  private settingIsSet(key: string): boolean {
    let value = this.getSettingRawValue(key)
    return value != undefined
  }

  storeSettings(): Observable<any> {
    return this.http.post(this.baseUrl, { settings: this.settings }).pipe(
      tap((results) => {
        if (results.success) {
          this.settingsSaved.emit()
        }
      })
    )
  }

  maybeMigrateSettings() {
    if (
      !Object.prototype.hasOwnProperty.call(
        this.settings,
        'documentListSize'
      ) &&
      localStorage.getItem(SETTINGS_KEYS.DOCUMENT_LIST_SIZE)
    ) {
      // lets migrate
      const successMessage = $localize`Successfully completed one-time migratration of settings to the database!`
      const errorMessage = $localize`Unable to migrate settings to the database, please try saving manually.`

      try {
        for (const key of Object.values(SETTINGS_KEYS)) {
          const value = localStorage.getItem(key)
          this.set(key, value)
        }
        this.set(
          SETTINGS_KEYS.LANGUAGE,
          this.cookieService.get(this.getLanguageCookieName())
        )
      } catch (error) {
        this.toastService.showError(errorMessage)
      }

      this.storeSettings()
        .pipe(first())
        .subscribe({
          next: () => {
            this.updateAppearanceSettings()
            this.toastService.showSuccess(successMessage)
          },
          error: (e) => {
            this.toastService.showError(errorMessage)
          },
        })
    }

    if (
      !this.settingIsSet(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED) &&
      this.get(SETTINGS_KEYS.UPDATE_CHECKING_BACKEND_SETTING) != 'default'
    ) {
      this.set(
        SETTINGS_KEYS.UPDATE_CHECKING_ENABLED,
        this.get(SETTINGS_KEYS.UPDATE_CHECKING_BACKEND_SETTING).toString() ===
          'true'
      )

      this.storeSettings()
        .pipe(first())
        .subscribe({
          error: (e) => {
            this.toastService.showError(
              'Error migrating update checking setting'
            )
          },
        })
    }
  }

  get updateCheckingIsSet(): boolean {
    return this.settingIsSet(SETTINGS_KEYS.UPDATE_CHECKING_ENABLED)
  }

  /**
   * Record the baseline version for "what's new" tracking.
   */
  private maybeSeedLastSeenVersion() {
    const currentVersion = this.get(SETTINGS_KEYS.VERSION)
    if (
      !currentVersion ||
      this.get(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION) ||
      !this.permissionsService.currentUserCan(
        PermissionAction.Change,
        PermissionType.UISettings
      )
    )
      return
    this.set(SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION, currentVersion)
    this.storeSettings()
      .pipe(first())
      .subscribe({ error: () => {} })
  }

  public markReleasesSeen(): Observable<any> {
    this.set(
      SETTINGS_KEYS.WHATS_NEW_LAST_SEEN_VERSION,
      this.get(SETTINGS_KEYS.VERSION)
    )
    return this.storeSettings()
  }

  /**
   * Offering remote OCR as a  choice only makes sense when an engine
   * is configured but is not already handling every document.
   */
  get remoteOCRIsSelectable(): boolean {
    return (
      this.get(SETTINGS_KEYS.REMOTE_OCR_CONFIGURED) &&
      this.get(SETTINGS_KEYS.REMOTE_OCR_MODE) !== RemoteOCRModeConfig.ALWAYS
    )
  }

  offerTour(): boolean {
    return this.dashboardIsEmpty() && !this.get(SETTINGS_KEYS.TOUR_COMPLETE)
  }

  completeTour() {
    const tourCompleted = this.get(SETTINGS_KEYS.TOUR_COMPLETE)
    if (
      !tourCompleted &&
      this.permissionsService.currentUserCan(
        PermissionAction.Change,
        PermissionType.UISettings
      )
    ) {
      this.set(SETTINGS_KEYS.TOUR_COMPLETE, true)
      this.storeSettings()
        .pipe(first())
        .subscribe(() => {
          this.toastService.show({
            content: $localize`You can restart the tour from the settings page.`,
            delay: 5000,
          })
        })
    }
  }

  updateDashboardViewsSort(dashboardViews: SavedView[]): Observable<any> {
    this.set(SETTINGS_KEYS.DASHBOARD_VIEWS_SORT_ORDER, [
      ...new Set(dashboardViews.map((v) => v.id)),
    ])
    return this.storeSettings()
  }

  updateSidebarViewsSort(sidebarViews: SavedView[]): Observable<any> {
    this.set(SETTINGS_KEYS.SIDEBAR_VIEWS_SORT_ORDER, [
      ...new Set(sidebarViews.map((v) => v.id)),
    ])
    return this.storeSettings()
  }

  sidebarItemIsHidden(item: HideableSidebarItemID): boolean {
    return (
      this.sidebarHiddenItemsEditing() ?? this.hiddenSidebarItems()
    ).includes(item)
  }

  updateSidebarItemVisibility(
    item: HideableSidebarItemID,
    visible: boolean
  ): void {
    const hiddenItems = new Set(
      this.sidebarHiddenItemsEditing() ?? this.hiddenSidebarItems()
    )
    if (visible) {
      hiddenItems.delete(item)
    } else {
      hiddenItems.add(item)
    }
    const updatedHiddenItems = [...hiddenItems]
    this.sidebarHiddenItemsEditing.set(updatedHiddenItems)
    this.sidebarHiddenItemsEditingChanged.emit(updatedHiddenItems)
  }

  updateSavedViewsVisibility(
    dashboardVisibleViewIds: number[],
    sidebarVisibleViewIds: number[]
  ): Observable<any> {
    this.set(SETTINGS_KEYS.DASHBOARD_VIEWS_VISIBLE_IDS, [
      ...new Set(dashboardVisibleViewIds),
    ])
    this.set(SETTINGS_KEYS.SIDEBAR_VIEWS_VISIBLE_IDS, [
      ...new Set(sidebarVisibleViewIds),
    ])
    return this.storeSettings()
  }
}
