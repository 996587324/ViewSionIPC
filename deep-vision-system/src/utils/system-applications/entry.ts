import {
  applicationRequest,
  createEntryProof,
  takeEntryProof
} from './client'

/** 沿用后端的票据校验，登录后直接进入当前后台。 */
export async function enterDefaultApplication(portalToken: string) {
  const appCode = 'A'
  const proof = createEntryProof(appCode)
  const { ticket } = await applicationRequest<{ ticket: string }>(
    '/api/system-applications/ticket',
    { appCode, codeChallenge: proof.challenge, state: proof.state },
    portalToken
  )
  return applicationRequest<{ token: string; displayName: string }>(
    '/api/system-applications/redeem',
    { appCode, ticket, state: proof.state, codeVerifier: takeEntryProof(appCode, proof.state) },
    portalToken
  )
}
