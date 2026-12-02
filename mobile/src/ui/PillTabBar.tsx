import type { BottomTabBarProps } from 'expo-router/build/layouts/Tabs';
import { CalendarDays, Folder, Inbox, LayoutGrid, Plus, Send, Server, Settings, Users, type LucideIcon } from 'lucide-react-native';
import { Pressable, View } from 'react-native';
import Animated, { FadeIn, LinearTransition } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { TAB_LABELS, type TabName } from '@/lib/roleTabs';
import { useTheme } from '@/theme/ThemeProvider';
import { fontFamily, radius } from '@/theme/tokens';
import { useGelenKutusu, useKullanicilar } from '@/api/hooks';

const ICONS: Record<TabName, LucideIcon> = {
  ozet: LayoutGrid,
  dosyalar: Folder,
  gelen: Inbox,
  gonderilenler: Send,
  randevu: CalendarDays,
  yeni: Plus,
  sistem: Server,
  kullanicilar: Users,
  ayarlar: Settings,
};

export function PillTabBar({ state, emitter, navigateToTab, visible }: BottomTabBarProps & { visible: TabName[] }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const routes = state.routes.filter((route) => visible.includes(route.name as TabName));
  const inbox = useGelenKutusu();
  const users = useKullanicilar();
  const pendingUsers = users.data?.bekleyen_sayisi ?? 0;
  const focusedName = state.routes[state.index]?.name;
  return (
    <View
      style={{
        position: 'absolute',
        left: 12,
        right: 12,
        bottom: Math.max(insets.bottom, 12),
        height: 64,
        borderRadius: radius.tab,
        backgroundColor: colors.deep,
        flexDirection: 'row',
        alignItems: 'center',
        paddingHorizontal: 6,
      }}
    >
      {routes.map((route) => {
        const name = route.name as TabName;
        const focused = route.name === focusedName;
        const Icon = ICONS[name];
        return (
          <Animated.View key={route.key} layout={LinearTransition.springify().damping(16)} style={{ flex: focused ? 2.2 : 1 }}>
            <Pressable
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              accessibilityLabel={TAB_LABELS[name]}
              onPress={() => {
                const event = emitter.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
                if (!focused && !event.defaultPrevented) navigateToTab(route.key);
              }}
              style={{
                height: 44,
                borderRadius: 15,
                backgroundColor: focused ? colors.accent : 'transparent',
                flexDirection: 'row',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 6,
              }}
            >
              <Icon size={19} strokeWidth={2.2} color={focused ? colors.onAccent : 'rgba(255,255,255,0.55)'} />
              {name === 'kullanicilar' && pendingUsers > 0 && <View style={{ minWidth: 17, height: 17, borderRadius: 9, backgroundColor: colors.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 }}><Animated.Text style={{ color: '#fff', fontSize: 10 }}>{pendingUsers}</Animated.Text></View>}
              {name === 'gelen' && (inbox.data?.length ?? 0) > 0 && <View style={{ minWidth: 17, height: 17, borderRadius: 9, backgroundColor: colors.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 }}><Animated.Text style={{ color: '#fff', fontSize: 10 }}>{inbox.data!.length}</Animated.Text></View>}
              {focused && (
                <Animated.Text
                  entering={FadeIn.duration(200)}
                  numberOfLines={1}
                  style={{ fontFamily: fontFamily[700], fontSize: 12, color: colors.onAccent }}
                >
                  {TAB_LABELS[name]}
                </Animated.Text>
              )}
            </Pressable>
          </Animated.View>
        );
      })}
    </View>
  );
}
