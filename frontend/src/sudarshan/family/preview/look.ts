// SUDARSHAN v0.28.0 (D33): one read as a member's own phone would be answered, for the owner's eyes:
// the admin op `preview` at OpenAlgo's owner bridge, under the owner's own session. Everything the
// family screens ask while he looks goes through here (`lookThrough` in api.ts), a tap on
// something that would change a thing included: the service refuses it in words, and nothing the
// tap carried is sent (a password never travels in an address).
import { FamilyError, type Look, NO_ANSWER } from '../api'
import { ownerApi, ownerProblem, UNREADABLE } from '../ownerApi'

export const SEE = '/family-members/see'

/** The address of the look at one member, their Dashboard first. */
export const seePath = (memberId: number): string => `${SEE}/${memberId}/`

export const lookAt =
  (memberId: number): Look =>
  async (spec, args, signal) => {
    const given = Object.entries(args).filter(
      ([, value]) => value !== undefined && value !== null && value !== ''
    )
    const carried = spec.method === 'GET' && given.length > 0
    let seen: { member_id: number; data: unknown }
    try {
      seen = await ownerApi.preview(
        {
          member_id: memberId,
          look: spec.name,
          ...(carried ? { args: JSON.stringify(Object.fromEntries(given)) } : {}),
        },
        signal
      )
    } catch (error) {
      const problem = ownerProblem(error)
      // The Family page's own words for no answer ask whether it was done: a look does nothing.
      const words = problem.code === 'unanswered' ? NO_ANSWER : problem.message
      throw new FamilyError(problem.code, words, problem.field)
    }
    // The answer names whose it is: one that is another member's is not shown.
    if (seen.member_id !== memberId || seen.data === undefined || seen.data === null)
      throw new FamilyError('unreadable', UNREADABLE)
    return seen.data
  }
