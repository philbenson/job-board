import type { GetToken } from '../api/request.ts'

export const TOKEN = 'header.payload.signature'

/** Gives `TOKEN`, as Clerk does while somebody is signed in. */
export const signedIn: GetToken = () => Promise.resolve(TOKEN)
