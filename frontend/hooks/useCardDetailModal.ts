'use client';

import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';

export const CARD_PARAM = 'card';

/**
 * Open state of one Card's detail modal. `/boards/<id>?card=<card_id>` opens it (Notifications,
 * search results and My Tasks link there; FE-28, design D-03).
 *
 * The parameter is read with `useSearchParams`, so the modal also opens after a soft navigation on
 * the same Board (a search result). `close` removes only the `card` parameter, so the same link can
 * open the Card again and a reload does not reopen it.
 */
export function useCardDetailModal(cardId: string): {
  isOpen: boolean;
  open: () => void;
  close: () => void;
} {
  const searchParams = useSearchParams();
  const isDeepLinked = searchParams.get(CARD_PARAM) === cardId;
  const [isOpen, setIsOpen] = useState(false);

  useEffect(() => {
    if (isDeepLinked) setIsOpen(true);
  }, [isDeepLinked]);

  const open = useCallback((): void => setIsOpen(true), []);

  const close = useCallback((): void => {
    setIsOpen(false);
    const url = new URL(window.location.href);
    if (url.searchParams.get(CARD_PARAM) !== cardId) return;
    url.searchParams.delete(CARD_PARAM);
    window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`);
  }, [cardId]);

  return { isOpen, open, close };
}
