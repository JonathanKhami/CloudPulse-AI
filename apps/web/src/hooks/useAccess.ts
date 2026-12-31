import { createContext, useContext } from 'react'

export type Role = 'admin' | 'viewer'
export const AccessContext = createContext({ admin: false, protected: false, logout: () => {} })
export const useAccess = () => useContext(AccessContext)
