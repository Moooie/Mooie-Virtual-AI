import { useState } from 'react';
import { AppShell } from './components/layout/AppShell';
import { useAppStore } from './hooks/useAppStore';
import { isConsolePage, pageToLogFilter } from './lib/envMeta';
import { LiveConsolePage } from './pages/console/LiveConsolePage';
import { AvatarSleepPage } from './pages/stream/AvatarSleepPage';
import { IdentityIdlePage } from './pages/stream/IdentityIdlePage';
import { YouTubeLivePage } from './pages/stream/YouTubeLivePage';
import { LiveTelemetryPage } from './pages/studio/LiveTelemetryPage';
import { ServicesControlPage } from './pages/studio/ServicesControlPage';
import { ApiVaultPage } from './pages/system/ApiVaultPage';
import { DeveloperToolsPage } from './pages/system/DeveloperToolsPage';
import { GameAdminPage } from './pages/system/GameAdminPage';
import { SkillsMaintenancePage } from './pages/system/SkillsMaintenancePage';
import { MicVoicePage } from './pages/voice/MicVoicePage';
import { VadTuningPage } from './pages/voice/VadTuningPage';
import type { LogServiceId, PageId } from './types/mooie';

export function App() {
  const store = useAppStore();
  const [activePage, setActivePage] = useState<PageId>('studio-services');
  const [consoleFilterOverride, setConsoleFilterOverride] = useState<LogServiceId | null>(null);

  function handleSelectPage(page: PageId) {
    setConsoleFilterOverride(null);
    setActivePage(page);
  }

  function handleOpenBuildLogs() {
    setConsoleFilterOverride('build');
    setActivePage('console-all');
  }

  const consoleMode = isConsolePage(activePage);
  const activeLogFilter = consoleFilterOverride ?? pageToLogFilter(activePage);

  function renderPage() {
    if (consoleMode) {
      return (
        <LiveConsolePage
          store={store}
          initialFilter={activeLogFilter}
          onNavigate={handleSelectPage}
        />
      );
    }

    switch (activePage) {
      case 'studio-services':
        return <ServicesControlPage store={store} onNavigate={handleSelectPage} />;
      case 'studio-telemetry':
        return <LiveTelemetryPage store={store} />;
      case 'stream-youtube':
        return <YouTubeLivePage store={store} />;
      case 'stream-identity':
        return <IdentityIdlePage store={store} />;
      case 'stream-avatar':
        return <AvatarSleepPage store={store} />;
      case 'voice-mic':
        return <MicVoicePage store={store} />;
      case 'voice-vad':
        return <VadTuningPage store={store} />;
      case 'system-game':
        return <GameAdminPage store={store} />;
      case 'system-skills':
        return <SkillsMaintenancePage store={store} />;
      case 'system-dev':
        return (
          <DeveloperToolsPage store={store} onOpenBuildLogs={handleOpenBuildLogs} />
        );
      case 'system-vault':
        return <ApiVaultPage store={store} />;
      default:
        return <ServicesControlPage store={store} onNavigate={handleSelectPage} />;
    }
  }

  return (
    <AppShell
      activePage={activePage}
      onSelectPage={handleSelectPage}
      store={store}
      fullBleed={consoleMode}
    >
      {renderPage()}
    </AppShell>
  );
}

export default App;
