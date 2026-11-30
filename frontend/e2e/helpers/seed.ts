import {
  addMember,
  createBoard,
  createColumn,
  createCard,
  createComment,
  createUser,
  type TestUser,
} from './api';

export interface MentionSeed {
  owner: TestUser;
  recipient: TestUser;
  boardId: string;
  cardId: string;
  cardTitle: string;
  columnName: string;
}

/**
 * Creates a Board with one Card and a Comment by the owner that mentions a second Team member, so
 * that the recipient has exactly one unread Notification (R9.1). Everything goes through the API.
 */
export async function seedMention(): Promise<MentionSeed> {
  const owner = await createUser();
  const recipient = await createUser();
  const board = await createBoard(owner, 'Mention Board');
  await addMember(owner, board.id, recipient.email);
  const columnName = 'To Do';
  const column = await createColumn(owner, board.id, columnName);
  const cardTitle = 'Review the release notes';
  const card = await createCard(owner, column.id, cardTitle);
  await createComment(owner, card.id, `@${recipient.username} please review`);
  return { owner, recipient, boardId: board.id, cardId: card.id, cardTitle, columnName };
}
