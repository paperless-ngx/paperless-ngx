import { Component, signal } from '@angular/core'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { FormsModule } from '@angular/forms'
import { By } from '@angular/platform-browser'
import { OcrTemplateZone } from 'src/app/data/ocr-template'
import { OcrTemplateEditorZoneInputComponent } from './ocr-template-editor-zone-input.component'

@Component({
  template: `<pngx-ocr-template-zone-input
    [(ngModel)]="text"
    [zones]="zones()"
  />`,
  imports: [FormsModule, OcrTemplateEditorZoneInputComponent],
})
class TestComponent {
  readonly text = signal('Bill {Total} due')
  readonly zones = signal([
    { name: 'Date' },
    { name: 'Total' },
  ] as OcrTemplateZone[])
}

describe('OcrTemplateEditorZoneInputComponent', () => {
  let fixture: ComponentFixture<TestComponent>
  let component: TestComponent
  let box: HTMLElement
  let zoneInput: OcrTemplateEditorZoneInputComponent

  beforeEach(async () => {
    fixture = TestBed.createComponent(TestComponent)
    component = fixture.componentInstance
    document.body.append(fixture.nativeElement)
    await update()
    const element = fixture.debugElement.query(
      By.directive(OcrTemplateEditorZoneInputComponent)
    )
    box = element.nativeElement
    zoneInput = element.injector.get(OcrTemplateEditorZoneInputComponent)
  })

  async function update() {
    fixture.detectChanges()
    await fixture.whenStable()
  }

  const chips = () => Array.from(box.querySelectorAll<HTMLElement>('.badge'))

  function type(text: string) {
    box.textContent = text
    window.getSelection().collapse(box.firstChild, text.length)
    box.dispatchEvent(new Event('input'))
    fixture.detectChanges()
  }

  it('shows zones as chips in their own color', () => {
    expect(box.textContent).toBe('Bill {Total} due')
    expect(chips()).toHaveLength(1)
    expect(chips()[0].getAttribute('contenteditable')).toBe('false')
    const swatch = () => chips()[0].querySelector<HTMLElement>('.p-1')
    const color = swatch().style.backgroundColor
    component.zones.update((zones) => zones.slice(1))
    fixture.detectChanges()
    expect(swatch().style.backgroundColor).not.toBe(color)
    component.zones.set([])
    fixture.detectChanges()
    expect(chips()).toHaveLength(1)
    expect(swatch()).toBeNull()
  })

  it('leaves the text alone while typing but turns a typed zone into a chip', () => {
    type('Paid')
    const node = box.firstChild
    expect(component.text()).toBe('Paid')
    expect(box.firstChild).toBe(node)
    type('Paid\n{Date}')
    expect(component.text()).toBe('Paid {Date}')
    expect(chips()).toHaveLength(1)
    expect(window.getSelection().anchorNode).toBe(box)
    expect(window.getSelection().anchorOffset).toBe(2)
  })

  it('removes line breaks the browser adds and keeps the cursor in place', async () => {
    component.text.set('{Date}{Total}')
    await update()
    for (const position of [0, 1]) {
      box.insertBefore(document.createElement('br'), box.childNodes[position])
      window.getSelection().collapse(box, position)
      box.dispatchEvent(new Event('input'))
      expect(box.querySelector('br')).toBeNull()
      expect(chips()).toHaveLength(2)
      expect(window.getSelection().anchorNode).toBe(box)
      expect(window.getSelection().anchorOffset).toBe(position)
    }
  })

  it('inserts a zone in place of the last selection', () => {
    window.getSelection().setBaseAndExtent(box.lastChild, 1, box.lastChild, 4)
    box.dispatchEvent(new Event('blur'))
    window.getSelection().removeAllRanges()
    zoneInput.insertZone('Date')
    expect(component.text()).toBe('Bill {Total} {Date}')
    expect(chips()).toHaveLength(2)
  })

  it('adds a space when a zone is inserted right after a word or zone', async () => {
    component.text.set('Bill')
    await update()
    zoneInput.insertZone('Date')
    expect(component.text()).toBe('Bill {Date}')
    component.text.set('{Date}')
    await update()
    zoneInput.insertZone('Total')
    expect(component.text()).toBe('{Date} {Total}')
  })
})
