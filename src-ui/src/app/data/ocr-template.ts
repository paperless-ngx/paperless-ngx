import { CustomFieldDataType } from './custom-field'
import { MatchingModel } from './matching-model'
import { ObjectWithPermissions } from './object-with-permissions'

export enum OcrZoneTarget {
  CustomField = 'custom_field',
  Title = 'title',
  Asn = 'asn',
  Created = 'created',
}

export enum OcrZoneTransform {
  None = 'none',
  Strip = 'strip',
  Uppercase = 'uppercase',
  Lowercase = 'lowercase',
  Numeric = 'numeric',
  StripPunctuation = 'strip_punctuation',
  Date = 'date',
  QrCode = 'qr_code',
}

export enum OcrZoneValueType {
  Text = 'text',
  Date = 'date',
  Number = 'number',
  Money = 'money',
  Boolean = 'boolean',
}

export const DEFAULT_OCR_ZONE_LANGUAGE = 'eng'

/** Custom field types zone OCR can write to. See models.py OCR_SUPPORTED_FIELD_TYPES. */
export const OCR_SUPPORTED_FIELD_TYPES: CustomFieldDataType[] = [
  CustomFieldDataType.String,
  CustomFieldDataType.Url,
  CustomFieldDataType.Date,
  CustomFieldDataType.Integer,
  CustomFieldDataType.Float,
  CustomFieldDataType.Monetary,
  CustomFieldDataType.LongText,
  CustomFieldDataType.Boolean,
]

export const OCR_BUILTIN_TARGETS = [
  { id: OcrZoneTarget.Title, name: $localize`Title` },
  { id: OcrZoneTarget.Asn, name: $localize`Archive serial number` },
  { id: OcrZoneTarget.Created, name: $localize`Date created` },
]

export interface OcrTemplateZone {
  id?: number
  name: string
  value_type?: OcrZoneValueType
  page?: number
  x: number
  y: number
  width: number
  height: number
  ocr_language: string
  transform: OcrZoneTransform
  date_format?: string
  validation_regex: string
  order: number
  zone_source_width?: number
  zone_source_height?: number
}

export interface OcrTemplateTarget {
  id?: number
  target: OcrZoneTarget
  custom_field: number | null
  source_zones: string[]
  combine_format: string
  template_text: string
  order: number
}

export interface OcrTemplate extends MatchingModel, ObjectWithPermissions {
  name: string
  sample_document: number | null
  source_width: number
  source_height: number
  enabled: boolean
  created?: string
  updated?: string
  zones: OcrTemplateZone[]
  targets: OcrTemplateTarget[]
}

export interface ZoneTestRequest {
  name: string
  value_type: OcrZoneValueType
  x: number
  y: number
  width: number
  height: number
  page: number
  ocr_language: string
  transform: OcrZoneTransform
  date_format?: string
  validation_regex: string
  zone_source_width?: number
  zone_source_height?: number
}

export interface OcrZoneTestResult {
  raw_text?: string | null
  value?: string | null
  typed_value?: string | null
  regex?: string
  regex_match?: boolean | null
  error?: string
}

export interface OcrZoneValue {
  name: string
  value_type?: OcrZoneValueType
  ocr_language: string
  date_format?: string
  order: number
  value: string | null
  failed: boolean
}

export interface OcrTargetTestResult {
  rendered: string | null
  value: string | null
  reason: string | null
  error: string | null
}

export type OcrZoneRunResponse =
  | { result: 'OK'; task_id: string }
  | { result: 'skipped'; reason: 'no_template' }
