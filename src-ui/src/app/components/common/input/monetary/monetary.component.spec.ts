import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import { provideHttpClientTesting } from '@angular/common/http/testing'
import { LOCALE_ID } from '@angular/core'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { NG_VALUE_ACCESSOR } from '@angular/forms'
import { MonetaryComponent } from './monetary.component'

describe('MonetaryComponent', () => {
  let component: MonetaryComponent
  let fixture: ComponentFixture<MonetaryComponent>

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MonetaryComponent],
      providers: [
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    fixture = TestBed.createComponent(MonetaryComponent)
    fixture.debugElement.injector.get(NG_VALUE_ACCESSOR)
    component = fixture.componentInstance
    fixture.detectChanges()
  })

  it('should set the currency code and monetary value correctly', () => {
    expect(component.currency).toEqual('USD') // default
    component.writeValue('G123.4')
    expect(component.currency).toEqual('G')

    component.writeValue('EUR123.4')
    expect(component.currency).toEqual('EUR')
    expect(component.monetaryValue).toEqual('123.40')
  })

  it('should set monetary value to fixed decimals', () => {
    component.monetaryValue = '10.5'
    component.monetaryValueChange(true)
    expect(component.monetaryValue).toEqual('10.50')
  })

  it('should set the default currency code based on LOCALE_ID', () => {
    expect(component.defaultCurrencyCode).toEqual('USD') // default
  })

  it('should support setting a default currency code', () => {
    component.defaultCurrency = 'EUR'
    expect(component.defaultCurrencyCode).toEqual('EUR')
  })

  it('should parse monetary value correctly', () => {
    expect(component['parseMonetaryValue']('123.4')).toEqual('123.4')
    expect(component['parseMonetaryValue']('123.4', true)).toEqual('123.40')
    expect(component['parseMonetaryValue']('123.4', false)).toEqual('123.4')
  })

  it('should handle currency change', () => {
    component.writeValue('USD123.4')
    component.currency = 'EUR'
    component.currencyChange()
    expect(component.currency).toEqual('EUR')
    expect(component.monetaryValue).toEqual('123.40')
  })

  it('should handle monetary value change', () => {
    component.writeValue('USD123.4')
    component.monetaryValue = '123.4'
    component.monetaryValueChange()
    expect(component.monetaryValue).toEqual('123.4')
    expect(component.value).toEqual('USD123.40')
  })

  it('should handle null values', () => {
    component.writeValue(null)
    expect(component.currency).toEqual('USD')
    expect(component.monetaryValue).toEqual('')
  })

  it('should handle zero values', () => {
    component.writeValue('USD0.00')
    expect(component.currency).toEqual('USD')
    expect(component.monetaryValue).toEqual('0.00')
    component.monetaryValue = '0'
    component.monetaryValueChange()
    expect(component.value).toEqual('USD0.00')
  })

  describe('with an empty amount', () => {
    let onChange: jest.Mock
    let amountInput: HTMLInputElement
    let currencyInput: HTMLInputElement

    const enter = async (input: HTMLInputElement, value: string) => {
      input.value = value
      input.dispatchEvent(new Event('input'))
      input.dispatchEvent(new Event('change'))
      fixture.changeDetectorRef.markForCheck()
      fixture.detectChanges()
      await fixture.whenStable()
    }

    beforeEach(async () => {
      onChange = jest.fn()
      component.registerOnChange(onChange)
      component.writeValue('EUR123.40')
      fixture.changeDetectorRef.markForCheck()
      fixture.detectChanges()
      await fixture.whenStable()
      ;[currencyInput, amountInput] =
        fixture.nativeElement.querySelectorAll('input')
    })

    it('should emit null when the amount is cleared', async () => {
      expect(amountInput.value).toEqual('123.40')
      await enter(amountInput, '')
      expect(onChange).toHaveBeenCalled()
      expect(onChange.mock.calls.every(([value]) => value === null)).toBe(true)
      expect(amountInput.value).toEqual('')
      expect(component.currency).toEqual('EUR')
    })

    it('should not emit a bare currency code', async () => {
      await enter(amountInput, '')
      onChange.mockClear()
      await enter(currencyInput, 'GBP')
      expect(onChange).toHaveBeenCalled()
      expect(onChange.mock.calls.every(([value]) => value === null)).toBe(true)
      expect(component.currency).toEqual('GBP')

      await enter(amountInput, '5')
      expect(onChange).toHaveBeenLastCalledWith('GBP5.00')
    })

    it('should not rewrite the input while the amount is incomplete', async () => {
      const setValue = jest.spyOn(amountInput, 'value', 'set')
      // Browsers report an empty value for incomplete numbers, e.g. "-"
      await enter(amountInput, '')
      expect(setValue).toHaveBeenCalledTimes(1) // only the one from the test
    })

    it('should clear the previous amount when a null value is written', () => {
      component.writeValue(null)
      expect(component.monetaryValue).toEqual('')
      expect(component.value).toBeNull()
    })
  })
})

describe.each([
  ['pt-BR', 'BRL'],
  ['pt-PT', 'EUR'],
])('MonetaryComponent (%s)', (locale, currency) => {
  let component: MonetaryComponent
  let fixture: ComponentFixture<MonetaryComponent>

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MonetaryComponent],
      providers: [
        { provide: LOCALE_ID, useValue: locale },
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    fixture = TestBed.createComponent(MonetaryComponent)
    fixture.debugElement.injector.get(NG_VALUE_ACCESSOR)
    component = fixture.componentInstance
    fixture.detectChanges()
  })

  it('should set the default currency code based on LOCALE_ID', () => {
    component.writeValue(null)
    expect(component.defaultCurrencyCode).toEqual(currency)
    expect(component.currency).toEqual(currency)
  })
})
