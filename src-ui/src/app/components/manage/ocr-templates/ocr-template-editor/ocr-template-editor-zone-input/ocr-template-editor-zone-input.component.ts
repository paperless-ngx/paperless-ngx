import {
  Component,
  effect,
  ElementRef,
  forwardRef,
  inject,
  input,
} from '@angular/core'
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms'
import { OcrTemplateZone } from 'src/app/data/ocr-template'
import { getTextZoneNames, ZONE_TOKEN } from '../editor-template'
import { getZoneColor } from '../zone-geometry'

/**
 * A text box that shows every {Zone} as a chip. textContent is still
 * the plain text of the field
 */
@Component({
  selector: 'pngx-ocr-template-zone-input',
  // the browser edits the content directly, so it can't come from a template
  template: '',
  styles: ':host { white-space: pre-wrap; }',
  providers: [
    {
      provide: NG_VALUE_ACCESSOR,
      useExisting: forwardRef(() => OcrTemplateEditorZoneInputComponent),
      multi: true,
    },
  ],
  host: {
    contenteditable: 'plaintext-only',
    role: 'textbox',
    tabindex: '0',
    spellcheck: 'false',
    '(input)': 'onInput()',
    '(blur)': 'onBlur()',
    '(keydown.enter)': '$event.preventDefault()',
  },
})
export class OcrTemplateEditorZoneInputComponent implements ControlValueAccessor {
  readonly zones = input.required<OcrTemplateZone[]>()

  readonly element: HTMLElement = inject(ElementRef).nativeElement

  // so cursor position is preserved when insert field is used
  private selection: [number, number]

  private onChange = (_text: string) => {}
  private onTouched = () => {}

  constructor() {
    // update the swatches when the zones change
    effect(() => this.render(this.element.textContent))
  }

  writeValue(text: string) {
    // prevent cursor jump
    if ((text ?? '') !== this.element.textContent) this.render(text ?? '')
  }

  registerOnChange(fn: (text: string) => void) {
    this.onChange = fn
  }

  registerOnTouched(fn: () => void) {
    this.onTouched = fn
  }

  insertZone(name: string) {
    const text = this.element.textContent
    const [start, end] = this.selection ?? [text.length, text.length]
    const before = text.slice(0, start)
    const separator = /[\p{L}\p{N}}]$/u.test(before) ? ' ' : ''
    const inserted = `${before}${separator}{${name}}`
    this.element.focus()
    this.update(inserted + text.slice(end), inserted.length)
  }

  protected onInput() {
    const text = this.element.textContent.replace(/[\r\n]+/g, ' ')
    const hasTypedZone = Array.from(this.element.childNodes).some(
      (node) =>
        node.nodeType === Node.TEXT_NODE &&
        getTextZoneNames(node.textContent).length
    )
    // for some reason chrome adds <br>s
    const hasLineBreak = !!this.element.querySelector('br')
    if (hasTypedZone || hasLineBreak || text !== this.element.textContent) {
      this.update(text, this.getSelection()[1])
    } else {
      this.onChange(text)
    }
  }

  protected onBlur() {
    this.selection = this.getSelection()
    this.onTouched()
  }

  private update(text: string, cursor: number) {
    this.render(text)
    this.setCursor(cursor)
    this.onChange(text)
  }

  private render(text: string) {
    const zones = this.zones()
    const nodes = text
      .split(ZONE_TOKEN)
      .map((part, i) => (i % 2 ? this.createChip(part, zones) : part))
    this.element.replaceChildren(...nodes.filter((node) => node !== ''))
  }

  private createChip(name: string, zones: OcrTemplateZone[]): HTMLElement {
    const chip = document.createElement('span')
    const index = zones.findIndex((zone) => zone.name.trim() === name.trim())
    chip.className =
      'badge border bg-body-secondary text-reset fw-normal text-wrap user-select-all'
    chip.setAttribute('contenteditable', 'false')
    const [open, close] = ['{', '}'].map((brace) => {
      const hidden = document.createElement('span')
      hidden.className = 'visually-hidden'
      hidden.textContent = brace
      return hidden
    })
    chip.append(open, name, close)
    if (index >= 0) {
      const swatch = document.createElement('span')
      swatch.className = 'd-inline-block p-1 me-1'
      swatch.style.borderRadius = '2px'
      swatch.style.backgroundColor = getZoneColor(index)
      chip.prepend(swatch)
    }
    return chip
  }

  private getSelection(): [number, number] {
    const selected = window.getSelection().getRangeAt(0)
    const range = document.createRange()
    range.setStart(this.element, 0)
    range.setEnd(selected.startContainer, selected.startOffset)
    const start = range.toString().length
    return [start, start + selected.toString().length]
  }

  private setCursor(position: number) {
    const selection = window.getSelection()
    if (position === 0) {
      selection.collapse(this.element, 0)
      return
    }
    for (const node of Array.from(this.element.childNodes)) {
      const { length } = node.textContent
      if (position <= length) {
        const range = document.createRange()
        if (node.nodeType === Node.TEXT_NODE) range.setStart(node, position)
        else range.setStartAfter(node)
        range.collapse(true)
        selection.removeAllRanges()
        selection.addRange(range)
        return
      }
      position -= length
    }
  }
}
