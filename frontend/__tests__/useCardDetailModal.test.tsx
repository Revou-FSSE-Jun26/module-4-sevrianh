import { act, renderHook } from '@testing-library/react';
import { useCardDetailModal } from '@/hooks/useCardDetailModal';

let search = '';

jest.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams(search) }));

function setUrl(query: string): void {
  search = query;
  window.history.replaceState(null, '', `/boards/b1${query ? `?${query}` : ''}`);
}

describe('useCardDetailModal', () => {
  beforeEach(() => setUrl(''));

  it('is closed when the URL has no card parameter', () => {
    const { result } = renderHook(() => useCardDetailModal('c1'));
    expect(result.current.isOpen).toBe(false);
  });

  it('opens when the card parameter equals its Card id', () => {
    setUrl('card=c1');
    const { result } = renderHook(() => useCardDetailModal('c1'));
    expect(result.current.isOpen).toBe(true);
  });

  it('stays closed when the card parameter names another Card', () => {
    setUrl('card=c2');
    const { result } = renderHook(() => useCardDetailModal('c1'));
    expect(result.current.isOpen).toBe(false);
  });

  it('opens after a soft navigation that adds the parameter on the same Board', () => {
    const { result, rerender } = renderHook(() => useCardDetailModal('c1'));
    expect(result.current.isOpen).toBe(false);
    setUrl('card=c1');
    rerender();
    expect(result.current.isOpen).toBe(true);
  });

  it('open() opens the modal without the parameter', () => {
    const { result } = renderHook(() => useCardDetailModal('c1'));
    act(() => result.current.open());
    expect(result.current.isOpen).toBe(true);
  });

  it('close() removes only the card parameter and keeps the invite token', () => {
    setUrl('invite=tok&card=c1');
    const { result } = renderHook(() => useCardDetailModal('c1'));
    expect(result.current.isOpen).toBe(true);
    act(() => result.current.close());
    expect(result.current.isOpen).toBe(false);
    expect(window.location.search).toBe('?invite=tok');
  });

  it('close() leaves the URL alone when the parameter names another Card', () => {
    setUrl('card=c2');
    const { result } = renderHook(() => useCardDetailModal('c1'));
    act(() => result.current.open());
    act(() => result.current.close());
    expect(window.location.search).toBe('?card=c2');
  });

  it('the same link opens the Card again after it was closed', () => {
    setUrl('card=c1');
    const { result, rerender } = renderHook(() => useCardDetailModal('c1'));
    act(() => result.current.close());
    // Next syncs useSearchParams with history.replaceState; the mock has to do it by hand.
    expect(window.location.search).toBe('');
    setUrl('');
    rerender();
    expect(result.current.isOpen).toBe(false);
    setUrl('card=c1');
    rerender();
    expect(result.current.isOpen).toBe(true);
  });
});
