import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import CardItem from '@/components/card/CardItem';
import type { Card } from '@/types/api';

let search = '';

jest.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams(search) }));
jest.mock('@/context/AuthContext', () => ({ useAuth: () => ({ token: 'tok' }) }));
jest.mock('@/hooks/useErrorHandler', () => ({ useErrorHandler: () => ({ handleError: jest.fn() }) }));
jest.mock('@/lib/apiClient', () => ({ apiClient: { get: jest.fn(), patch: jest.fn(), post: jest.fn() } }));
jest.mock('@/components/card/CardDetailModal', () => ({
  __esModule: true,
  default: ({ card, onClose }: { card: Card; onClose: () => void }) => (
    <div role="dialog" aria-label={`Detail of ${card.title}`}>
      <button onClick={onClose}>Close detail</button>
    </div>
  ),
}));

const card: Card = {
  id: 'card1',
  title: 'Review the release notes',
  description: '',
  order: 1,
  column_id: 'c1',
  assignee_id: null,
  assignee: null,
  created_by_id: 'u1',
  completed_at: null,
  created_at: '2024-01-01',
  updated_at: '2024-01-01',
};

function setUrl(query: string): void {
  search = query;
  window.history.replaceState(null, '', `/boards/b1${query ? `?${query}` : ''}`);
}

function renderItem() {
  return render(
    <CardItem
      card={card}
      isReadOnly={false}
      isAdmin={false}
      members={[]}
      columnId="c1"
      draggingCardId={null}
      onDragStart={jest.fn()}
      onDragEnd={jest.fn()}
      onUpdated={jest.fn()}
      onDeleted={jest.fn()}
    />,
  );
}

describe('CardItem deep link (?card=)', () => {
  beforeEach(() => setUrl(''));

  it('opens the detail modal on load when ?card= equals its id', () => {
    setUrl('card=card1');
    renderItem();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('does not open when ?card= is absent or names another Card', () => {
    renderItem();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    setUrl('card=other');
    renderItem();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('opens on a click of the title without the parameter', () => {
    renderItem();
    fireEvent.click(screen.getByRole('button', { name: card.title }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('removes ?card= from the URL when the modal is closed', () => {
    setUrl('card=card1');
    renderItem();
    fireEvent.click(screen.getByRole('button', { name: 'Close detail' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(window.location.search).toBe('');
  });
});
