import type { GetToken } from '../api/request.ts'

export const TOKEN = 'header.payload.signature'

export const signedIn: GetToken = () => Promise.resolve(TOKEN)
