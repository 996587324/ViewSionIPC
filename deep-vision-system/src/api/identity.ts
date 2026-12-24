import request from '@/utils/http'
import type { AppRouteRecord } from '@/types/router'

export interface UserRecord {
  id: string
  username: string
  display_name: string
  enabled: boolean
  roles: string[]
  legacy_user_id: string | null
  created_at: string
}
export interface RoleRecord {
  id: string
  name: string
  description: string
  built_in: boolean
  permissions: string[]
  menu_ids: string[]
}
export interface MenuRecord extends AppRouteRecord {
  id: string
  title: string
  enabled: boolean
  sort: number
  permission: string
  children?: MenuRecord[]
}
export interface Choice {
  id: string
  name: string
}
export type UserSave = Pick<UserRecord, 'username' | 'display_name' | 'enabled' | 'roles'> & {
  password?: string
}
export type RoleSave = Pick<RoleRecord, 'name' | 'description' | 'permissions' | 'menu_ids'>
const root = '/vision-api/system'

export const identityApi = {
  users: (params: { search: string; current: number; size: number }) =>
    request.get<{ records: UserRecord[]; total: number }>({ url: `${root}/users`, params }),
  access: (id:string) => request.get<{routes:Choice[], restrictions:string[], roles:string[]}>({url: `${root}/users/${id}/access`}),
  saveAccess: (id:string, restrictions:string[]) => request.put({url: `${root}/users/${id}/access`,data:{restrictions}}),
  roleOptions: () => request.get<Choice[]>({ url: `${root}/users/role-options` }),
  createUser: (data: UserSave) => request.post({ url: `${root}/users`, data }),
  updateUser: (id: string, data: UserSave) => request.put({ url: `${root}/users/${id}`, data }),
  deleteUser: (id: string) => request.del({ url: `${root}/users/${id}` }),
  roles: () => request.get<RoleRecord[]>({ url: `${root}/roles` }),
  catalog: () =>
    request.get<{ permissions: Choice[]; menus: Choice[] }>({ url: `${root}/roles/catalog` }),
  createRole: (data: RoleSave) => request.post({ url: `${root}/roles`, data }),
  updateRole: (id: string, data: RoleSave) => request.put({ url: `${root}/roles/${id}`, data }),
  deleteRole: (id: string) => request.del({ url: `${root}/roles/${id}` }),
  menus: () => request.get<MenuRecord[]>({ url: `${root}/menus` }),
  updateMenu: (id: string, data: { title: string; icon: string; enabled: boolean; sort: number }) =>
    request.put({ url: `${root}/menus/${id}`, data }),
  navigation: () => request.get<AppRouteRecord[]>({ url: '/vision-api/navigation' })
}
