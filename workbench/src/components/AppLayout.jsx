import React from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { SOURCE_LABELS, useWorkbench } from '../context/WorkbenchContext';
import {
  FlaskIcon,
  GaugeIcon,
  ListIcon,
  PlugIcon,
  SlidersIcon,
  ThemeIcon,
  UnplugIcon,
  WheelLogoIcon,
} from './Icons';

export default function AppLayout() {
  const {
    theme,
    toggleTheme,
    state,
    sseConnected,
    anySerialConnected,
    serialSupported,
    serialMeta,
    toggleSerialPort,
    disconnectAllSerial,
    postCommand,
  } = useWorkbench();

  const { pathname } = useLocation();
  const sourceMode = state?.source?.mode || 'waiting';
  const openIncidents = (state?.incidents || []).filter((x) => x.status === 'OPEN').length;
  const datasetActive = Boolean(state?.dataset?.active);
  const usbCount = Number(serialMeta[1].connected) + Number(serialMeta[2].connected);

  const portState = !sseConnected
    ? 'warn'
    : anySerialConnected || sourceMode === 'serial' || sourceMode === 'wifi' || sourceMode === 'ip_poll'
      ? 'connected'
      : sourceMode === 'simulator'
        ? 'sim'
        : 'none';

  const activeUsbLabel = serialMeta[1].connected
    ? serialMeta[1].label || 'USB'
    : serialMeta[2].label || 'USB';

  const portLabel = !sseConnected
    ? 'Перепідключення…'
    : anySerialConnected
      ? `${activeUsbLabel}${usbCount > 1 ? ` (${usbCount})` : ''} · 115200`
      : SOURCE_LABELS[sourceMode] || 'Порт не підключено';

  const isIncidents = pathname === '/incidents' || pathname === '/blackbox';
  const isTest = pathname === '/test' || pathname === '/dataset';
  const isSettings = pathname === '/settings' || pathname === '/cli';

  const handleDisconnect = async () => {
    if (anySerialConnected) {
      await disconnectAllSerial();
    } else if (sourceMode === 'simulator') {
      await postCommand({ action: 'simulator', enabled: false });
    } else if (sourceMode === 'ip_poll') {
      await postCommand({ action: 'ip_poll', url: null });
    }
  };

  return (
    <>
      <header className="topbar">
        <Link className="brand" to="/">
          <span className="brand-mark">
            <WheelLogoIcon />
          </span>
          <span>
            <span className="brand-name">TechBIT</span>{' '}
            <span className="brand-sub">панель стенду</span>
          </span>
        </Link>

        <nav className="nav" aria-label="Розділи">
          <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : '')}>
            <GaugeIcon />
            <span>Датчики</span>
          </NavLink>

          <Link to="/incidents" className={isIncidents ? 'active' : ''} aria-current={isIncidents ? 'page' : undefined}>
            <ListIcon />
            <span>Події</span>
            {openIncidents > 0 && (
              <span className="nav-count" aria-label={`${openIncidents} відкриті`}>
                {openIncidents}
              </span>
            )}
          </Link>

          <Link to="/test" className={isTest ? 'active' : ''} aria-current={isTest ? 'page' : undefined}>
            <FlaskIcon />
            <span>Тест</span>
            {datasetActive && <span className="nav-rec-dot" title="Йде запис" aria-label="Йде запис" />}
          </Link>

          <Link to="/settings" className={isSettings ? 'active' : ''} aria-current={isSettings ? 'page' : undefined}>
            <SlidersIcon />
            <span>Налаштування</span>
          </Link>
        </nav>

        <div className="topbar-end">
          <span className="port" data-state={portState}>
            <span className="port-dot" aria-hidden="true" />
            <span className="port-text">{portLabel}</span>
          </span>

          {anySerialConnected || sourceMode === 'simulator' || sourceMode === 'ip_poll' ? (
            <button className="btn btn-sm" type="button" onClick={handleDisconnect}>
              <UnplugIcon />
              <span>{sourceMode === 'simulator' && !anySerialConnected ? 'Стоп симулятор' : 'Відключити'}</span>
            </button>
          ) : serialSupported ? (
            <button className="btn btn-sm btn-primary" type="button" onClick={() => toggleSerialPort(1)}>
              <PlugIcon />
              <span>Підключити порт</span>
            </button>
          ) : null}

          <button
            className="btn btn-sm btn-quiet btn-icon"
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Увімкнути світлу тему' : 'Увімкнути темну тему'}
            title={theme === 'dark' ? 'Світла тема' : 'Темна тема'}
          >
            <ThemeIcon />
          </button>
        </div>
      </header>

      <main className="page">
        <Outlet />
      </main>
    </>
  );
}
