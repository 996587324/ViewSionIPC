import { applicationRequest, type ApplicationCode } from '@/utils/system-applications/client'
export interface ApplicationGrant {
  userId: string
  appCode: ApplicationCode
  enabled: boolean
  useLegacyPermissions: boolean
  allResources: boolean
  permissions: string[]
  mcpScopes: string[]
  lineCodes: string[]
  projectCodes: string[]
  deviceCodes: string[]
  sourceKeys: string[]
}
export interface GrantTemplate {
  id: string
  name: string
  version: number
  grant: Omit<ApplicationGrant, 'appCode'> & { appCode: ApplicationCode | 'AB' }
}
export type ResourceScope = Pick<
  ApplicationGrant,
  'allResources' | 'lineCodes' | 'projectCodes' | 'deviceCodes' | 'sourceKeys'
>
export const emptyResourceScope = (): ResourceScope => ({
  allResources: false,
  lineCodes: [],
  projectCodes: [],
  deviceCodes: [],
  sourceKeys: []
})
export interface ResourceGroup {
  id: string
  name: string
  appCode: ApplicationCode | 'AB'
  version: number
  scope: ResourceScope
}
export interface RoleApplicationGrant {
  appCode: ApplicationCode
  templateId: string
  scope?: ResourceScope | null
  resourceGroupId?: string | null
}
export const resourceGroups = () =>
  applicationRequest<ResourceGroup[]>('/api/system-applications/resource-groups')
export interface GrantSources {
  platformAdministrator: boolean
  legacyRoles: { roleCode: string; roleName: string; permissions: string[] }[]
  legacyAccountPermissions: string[]
  applications: {
    appCode: string
    enabled: boolean
    useLegacyPermissions: boolean
    directPermissions: string[]
    effectivePermissions: string[]
    mcpScopes: string[]
    allResources: boolean
    roleManaged?: boolean
    hasDirectGrant?: boolean
    roleTemplates?: { roleCode: string; roleName?: string; templateName: string }[]
    processDescriptions?: string[]
  }[]
}
export const emptyApplicationGrant = (appCode: ApplicationCode): ApplicationGrant => ({
  userId: '',
  appCode,
  enabled: false,
  useLegacyPermissions: false,
  allResources: false,
  permissions: [],
  mcpScopes: [],
  lineCodes: [],
  projectCodes: [],
  deviceCodes: [],
  sourceKeys: []
})
export const grantTemplates = () =>
  applicationRequest<GrantTemplate[]>('/api/system-applications/grant-templates')
export const templateApplies = (template: GrantTemplate, appCode: ApplicationCode) =>
  template.grant.appCode === appCode || template.grant.appCode === 'AB'
export const grantSources = (id: string) =>
  applicationRequest<GrantSources>(
    `/api/system-applications/grant-sources/${encodeURIComponent(id)}`
  )
export const grantCatalog = () =>
  applicationRequest<{
    applications: { appCode: ApplicationCode; displayName: string }[]
    menus: { menuName: string; metaTitle: string }[]
  }>('/api/system-applications/administration')
export const mcpScopeChoices = [
  'process.read',
  'process.write',
  'dashboard.read',
  'device-card.read',
  'device-history.read',
  'device-alert.read',
  'device-alert.write',
  'project.read',
  'edge.overview.read',
  'edge.device.read',
  'edge.queue.read',
  'edge.event.read',
  'user.audit.read',
  'clawbot.read',
  'clawbot.write'
]
