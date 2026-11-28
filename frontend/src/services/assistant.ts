/** No assistant route exists: do not send chat prompts to unrelated agent workflows. */
export const assistantService = {
  available: false as const,
  sendMessage(): never {
    throw new Error('The backend has no grounded conversational assistant endpoint yet.')
  },
}
