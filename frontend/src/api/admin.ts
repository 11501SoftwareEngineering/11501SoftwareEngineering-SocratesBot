import { apiClient } from './client'

/**
 * 管理員：老師帳號管理。
 * 欄位名稱照 docs/API功能規格.md v0.2。
 */

export interface CreateTeacherPayload {
  account_id: string
  name: string
}

/** 建立老師後回傳的一次性初始密碼，只會出現這一次 */
export interface TeacherPasswordResponse {
  account_id: string
  name: string
  password: string
}

export const adminApi = {
  async createTeacher(payload: CreateTeacherPayload) {
    const res = await apiClient.post<TeacherPasswordResponse>('/admin/teachers', payload)
    return res.data
  },
  deleteTeacher(teacherId: string) {
    return apiClient.delete(`/admin/teachers/${encodeURIComponent(teacherId)}`)
  },
}
