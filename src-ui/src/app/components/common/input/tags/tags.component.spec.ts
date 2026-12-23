import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import { provideHttpClientTesting } from '@angular/common/http/testing'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import {
  FormsModule,
  NG_VALUE_ACCESSOR,
  ReactiveFormsModule,
} from '@angular/forms'
import { RouterTestingModule } from '@angular/router/testing'
import {
  NgbAccordionModule,
  NgbModal,
  NgbModalModule,
  NgbModalRef,
  NgbPopoverModule,
} from '@ng-bootstrap/ng-bootstrap'
import { NgSelectModule } from '@ng-select/ng-select'
import { of } from 'rxjs'
import {
  DEFAULT_MATCHING_ALGORITHM,
  MATCH_ALL,
} from 'src/app/data/matching-model'
import { Tag } from 'src/app/data/tag'
import { IfOwnerDirective } from 'src/app/directives/if-owner.directive'
import { TagService } from 'src/app/services/rest/tag.service'
import { SettingsService } from 'src/app/services/settings.service'
import { ToastService } from 'src/app/services/toast.service'
import { TagEditDialogComponent } from '../../edit-dialog/tag-edit-dialog/tag-edit-dialog.component'
import { CheckComponent } from '../check/check.component'
import { ColorComponent } from '../color/color.component'
import { PermissionsFormComponent } from '../permissions/permissions-form/permissions-form.component'
import { SelectComponent } from '../select/select.component'
import { TextComponent } from '../text/text.component'
import { TagsComponent } from './tags.component'

const tags: Tag[] = [
  {
    id: 1,
    name: 'Tag1',
    is_inbox_tag: false,
    matching_algorithm: DEFAULT_MATCHING_ALGORITHM,
  },
  {
    id: 2,
    name: 'Tag2',
    is_inbox_tag: true,
    matching_algorithm: MATCH_ALL,
    match: 'str',
  },
  {
    id: 10,
    name: 'Tag10',
    is_inbox_tag: false,
    matching_algorithm: DEFAULT_MATCHING_ALGORITHM,
  },
]

describe('TagsComponent', () => {
  let component: TagsComponent
  let fixture: ComponentFixture<TagsComponent>
  let modalService: NgbModal
  let settingsService: SettingsService

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [
        FormsModule,
        ReactiveFormsModule,
        NgSelectModule,
        RouterTestingModule,
        NgbModalModule,
        NgbAccordionModule,
        NgbPopoverModule,
        TagsComponent,
        TagEditDialogComponent,
        TextComponent,
        ColorComponent,
        IfOwnerDirective,
        SelectComponent,
        TextComponent,
        PermissionsFormComponent,
        ColorComponent,
        CheckComponent,
      ],
      providers: [
        {
          provide: TagService,
          useValue: {
            listAll: () =>
              of({
                results: tags,
              }),
            create: () =>
              of({
                name: 'bar',
                id: 99,
                color: '#fff000',
              }),
          },
        },
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    modalService = TestBed.inject(NgbModal)
    settingsService = TestBed.inject(SettingsService)
    settingsService.currentUser.set({ id: 1 } as any)
    fixture = TestBed.createComponent(TagsComponent)
    fixture.debugElement.injector.get(NG_VALUE_ACCESSOR)
    component = fixture.componentInstance
    fixture.detectChanges()

    window.PointerEvent = MouseEvent as any
  })

  it('should support suggestions', () => {
    expect(component.value).toHaveLength(0)
    component.value = []
    component.tags = tags
    component.suggestions = [1, 2]
    fixture.detectChanges()
    const suggestionAnchor: HTMLAnchorElement =
      fixture.nativeElement.querySelector('a')
    suggestionAnchor.click()
    expect(component.value).toEqual([1])
  })

  it('should support create new and open a modal', () => {
    let activeInstances: NgbModalRef[]
    modalService.activeInstances.subscribe((v) => (activeInstances = v))
    component.createTag('foo')
    expect(modalService.hasOpenModals()).toBeTruthy()
    expect(activeInstances[0].componentInstance.object.name).toEqual('foo')
  })

  it('should show a toast when creating a tag fails', () => {
    const toastSpy = jest.spyOn(TestBed.inject(ToastService), 'showError')
    let activeInstances: NgbModalRef[]
    modalService.activeInstances.subscribe((v) => (activeInstances = v))
    component.createTag('Example')
    const error = { error: { non_field_errors: ['Duplicate name'] } }
    activeInstances[0].componentInstance.failed.emit(error)
    expect(toastSpy).toHaveBeenCalledTimes(1)
    expect(toastSpy).toHaveBeenCalledWith(
      'Error occurred while creating tag.',
      error
    )
  })

  it('should support create new using last search term and open a modal', () => {
    settingsService.currentUser.set({ id: 1 })
    let activeInstances: NgbModalRef[]
    modalService.activeInstances.subscribe((v) => (activeInstances = v))
    component.select.filter('foobar')
    component.createTag()
    expect(modalService.hasOpenModals()).toBeTruthy()
    expect(activeInstances[0].componentInstance.object.name).toEqual('foobar')
  })

  it('support remove tags', () => {
    component.tags = tags
    component.value = [1, 2]
    component.removeTag(2)
    expect(component.value).toEqual([1])

    component.disabled = true
    component.removeTag(1)
    expect(component.value).toEqual([1])
  })

  it('should get tags', () => {
    component.tags = null
    expect(component.getTag(2)).toBeNull()
    component.tags = tags
    expect(component.getTag(2)).toEqual(tags[1])
    expect(component.getTag(4)).toBeUndefined()
  })

  it('should search tags by independent normalized terms including parents', () => {
    const parent: Tag = { id: 11, name: 'Financ\u00e9' }
    const child: Tag = { id: 12, name: 'Taxes 2026', parent: parent.id }
    component.tags = [parent, child]

    expect(component.searchFn('finance 26', child)).toBeTruthy()
    expect(component.searchFn('finance receipt', child)).toBeFalsy()
  })

  it('should emit filtered documents', () => {
    component.value = [10]
    component.tags = tags
    const emitSpy = jest.spyOn(component.filterDocuments, 'emit')
    component.onFilterDocuments()
    expect(emitSpy).toHaveBeenCalledWith([tags[2]])
  })

  it('should remove all descendants from selection', () => {
    const c: Tag = { id: 4, name: 'c' }
    const b: Tag = { id: 3, name: 'b', children: [c] }
    const a: Tag = { id: 2, name: 'a' }
    const root: Tag = { id: 1, name: 'root', children: [a, b] }

    const inputIDs = [2, 3, 4, 99]
    const result = (component as any).removeChildren(inputIDs, root)
    expect(result).toEqual([99])
  })

  it('should append all parents recursively', () => {
    const root: Tag = { id: 1, name: 'root' }
    const mid: Tag = { id: 2, name: 'mid', parent: 1 }
    const leaf: Tag = { id: 3, name: 'leaf', parent: 2 }
    component.tags = [root, mid, leaf]

    component.value = []
    component.onAdd(leaf)
    expect(component.value).toEqual([2, 1])

    // Calling onAdd on a root should not change value
    component.onAdd(root)
    expect(component.value).toEqual([2, 1])
  })

  it('should propagate parents added via ng-select selection', () => {
    const parent: Tag = { id: 1, name: 'parent' }
    const child: Tag = { id: 2, name: 'child', parent: 1 }
    component.tags = [parent, child]
    fixture.detectChanges()
    let propagated: number[]
    component.registerOnChange((value: number[]) => (propagated = value))

    component.value = []
    component.select.select(component.select.itemsList.findItem(child.id))

    expect(component.value).toEqual([2, 1])
    expect(propagated).toEqual([2, 1])
  })

  it('should not add parents or remove children when not preserving hierarchy', () => {
    const parent: Tag = { id: 1, name: 'parent' }
    const child: Tag = { id: 2, name: 'child', parent: 1 }
    parent.children = [child]
    component.tags = [parent, child]
    component.preserveHierarchy = false

    component.value = []
    component.addTag(2)
    expect(component.value).toEqual([2])

    component.value = [1, 2]
    component.removeTag(1)
    expect(component.value).toEqual([2])
  })

  it('should not duplicate parents when adding sibling nested tags', () => {
    const root: Tag = { id: 1, name: 'root' }
    const parent: Tag = { id: 2, name: 'parent', parent: 1 }
    const leafA: Tag = { id: 3, name: 'leaf-a', parent: 2 }
    const leafB: Tag = { id: 4, name: 'leaf-b', parent: 2 }
    component.tags = [root, parent, leafA, leafB]

    component.value = []
    component.addTag(3)
    component.addTag(4)

    expect(component.value).toEqual([3, 2, 1, 4])
  })

  it('should return ancestors from root to parent using getParentChain', () => {
    const root: Tag = { id: 1, name: 'root' }
    const mid: Tag = { id: 2, name: 'mid', parent: 1 }
    const leaf: Tag = { id: 3, name: 'leaf', parent: 2 }
    component.tags = [root, mid, leaf]

    expect(component.getParentChain(3).map((t) => t.id)).toEqual([1, 2])
    expect(component.getParentChain(2).map((t) => t.id)).toEqual([1])
    expect(component.getParentChain(1).map((t) => t.id)).toEqual([])
    // Non-existent id
    expect(component.getParentChain(999).map((t) => t.id)).toEqual([])
  })

  it('should handle cyclic parents via guard in getParentChain', () => {
    const one: Tag = { id: 1, name: 'one', parent: 2 }
    const two: Tag = { id: 2, name: 'two', parent: 1 }
    component.tags = [one, two]

    const chain = component.getParentChain(1)
    // Guard avoids infinite loop; chain contains both nodes once
    expect(chain.map((t) => t.id)).toEqual([1, 2])
  })

  it('should stop when parent does not exist in getParentChain', () => {
    const lone: Tag = { id: 5, name: 'lone', parent: 999 }
    component.tags = [lone]
    expect(component.getParentChain(5)).toEqual([])
  })

  describe('hierarchy', () => {
    const root: Tag = { id: 1, name: 'root' }
    const mid: Tag = { id: 2, name: 'mid', parent: 1 }
    const leaf: Tag = { id: 3, name: 'leaf', parent: 2 }
    const other: Tag = { id: 4, name: 'other' }

    beforeEach(() => {
      component.tags = [root, mid, leaf, other]
      component.value = [3, 2, 1, 4]
    })

    it('should treat ancestors of another selected tag as implied', () => {
      expect([1, 2, 3, 4].map((id) => component.isImplied(id))).toEqual([
        true,
        true,
        false,
        false,
      ])
      component.preserveHierarchy = false
      expect(component.isImplied(1)).toBe(false)
    })

    it('should remove a whole badge, keeping ancestors other tags still need', () => {
      component.removeBadge(3)
      expect(component.value).toEqual([4])

      const sibling: Tag = { id: 5, name: 'sibling', parent: 1 }
      component.tags = [root, mid, leaf, other, sibling]
      component.value = [3, 2, 1, 5, 4]
      component.removeBadge(3)
      expect(component.value).toEqual([1, 5, 4])
    })

    it('should remove only the tag itself from a badge when hierarchy is not shown', () => {
      component.preserveHierarchy = false
      component.removeBadge(3)
      expect(component.value).toEqual([2, 1, 4])
    })

    it('should remove the last visible tag on backspace, not a hidden ancestor', () => {
      const backspace = new KeyboardEvent('keydown', { key: 'Backspace' })
      expect(component.onKeyDown(backspace)).toBe(false)
      expect(component.value).toEqual([3, 2, 1])
      expect(component.onKeyDown(backspace)).toBe(false)
      expect(component.value).toEqual([2, 1])

      // nothing hidden: leave it to ng-select
      component.value = [4]
      expect(component.onKeyDown(backspace)).toBe(true)
      expect(
        component.onKeyDown(new KeyboardEvent('keydown', { key: 'a' }))
      ).toBe(true)
    })
  })

  describe('hidden tags', () => {
    // 98, 99 are not in the tags list i.e. the user cannot view them
    beforeEach(() => {
      component.tags = tags
      component.value = [1, 98, 2, 99]
      fixture.detectChanges()
    })

    it('should collapse hidden tags into a single badge', async () => {
      await fixture.whenStable()
      fixture.detectChanges()
      expect(component.hiddenTagIds).toEqual([98, 99])
      expect(component.isHidden(1)).toBe(false)
      const badges = fixture.nativeElement.querySelectorAll('.ng-value')
      const visible = Array.from(badges).filter(
        (b: HTMLElement) => !b.querySelector('.implied-tag')
      ) as HTMLElement[]
      expect(visible).toHaveLength(3)
      expect(visible[1].textContent).toContain('2 hidden')
    })

    it('should only recompute hidden tags when the value or tags change', () => {
      const first = component.hiddenTagIds
      expect(component.hiddenTagIds).toBe(first)
      component.value = [1, 99]
      expect(component.hiddenTagIds).toEqual([99])
      component.tags = [...tags, { id: 99, name: 'now visible' }]
      expect(component.hiddenTagIds).toEqual([])
    })

    it('should not treat tags as hidden before tags load', () => {
      ;(component as any).tagsLoaded = false
      expect(component.hiddenTagIds).toEqual([])
    })

    it('should not treat a hidden ancestor of a visible tag as hidden', () => {
      component.tags = [{ id: 3, name: 'child', parent: 98 }]
      component.value = [3, 98]
      expect(component.hiddenTagIds).toEqual([])
    })

    it('should keep hidden tags when ng-select changes the selection', () => {
      component.onModelChange([])
      expect(component.value).toEqual([98, 99])
      component.onModelChange([1, 10])
      expect(component.value).toEqual([1, 10, 98, 99])
    })

    it('should skip hidden tags on backspace', () => {
      const backspace = new KeyboardEvent('keydown', { key: 'Backspace' })
      expect(component.onKeyDown(backspace)).toBe(false)
      expect(component.value).toEqual([1, 98, 99])
      expect(component.onKeyDown(backspace)).toBe(false)
      expect(component.onKeyDown(backspace)).toBe(false)
      expect(component.value).toEqual([98, 99])
    })

    it('should remove all hidden tags after confirmation', () => {
      let propagated: number[]
      component.registerOnChange((value: number[]) => (propagated = value))
      let activeInstances: NgbModalRef[]
      modalService.activeInstances.subscribe((v) => (activeInstances = v))

      component.removeHiddenTags()
      expect(modalService.hasOpenModals()).toBeTruthy()
      expect(component.value).toEqual([1, 98, 2, 99])

      activeInstances[0].componentInstance.confirmClicked.emit()
      expect(component.value).toEqual([1, 2])
      expect(propagated).toEqual([1, 2])
    })

    it('should not remove hidden tags when disabled or none exist', () => {
      component.disabled = true
      component.removeHiddenTags()
      expect(modalService.hasOpenModals()).toBeFalsy()
      component.disabled = false
      component.value = [1]
      component.removeHiddenTags()
      expect(modalService.hasOpenModals()).toBeFalsy()
    })
  })
})
