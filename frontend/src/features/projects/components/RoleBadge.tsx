import type { ProjectRole } from '../api/projectApi'
import { formatRoleLabel } from '../utils'

export function RoleBadge({ role }: { role: ProjectRole }) {
  return (
    <span className={`role-badge role-badge--${role}`}>
      {formatRoleLabel(role)}
    </span>
  )
}
