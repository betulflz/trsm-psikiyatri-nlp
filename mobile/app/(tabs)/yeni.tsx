import { RoleGuard } from '@/auth/RoleGuard';
import { rolesForTab } from '@/lib/roleTabs';
import { YeniHastaEkrani } from '@/features/yeni-hasta/YeniHastaEkrani';

export default function Yeni() {
  return (
    <RoleGuard allow={rolesForTab('yeni')}>
      <YeniHastaEkrani />
    </RoleGuard>
  );
}
