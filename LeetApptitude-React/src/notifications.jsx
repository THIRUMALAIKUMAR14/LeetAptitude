import React, { useEffect, useRef, useState } from 'react';
import { Bell } from 'lucide-react';
import { getCookie } from './webauthn';

export function NotificationBell({ onSelectThread, refreshSignal }) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState([]);
  const wrapRef = useRef(null);

  async function fetchNotifications() {
    try {
      const res = await fetch('/api/notifications');
      if (!res.ok) return;
      const data = await res.json();
      setUnread(data.unread || 0);
      setItems(data.items || []);
    } catch {}
  }

  useEffect(() => {
    fetchNotifications();
    const timer = setInterval(() => {
      if (!document.hidden) fetchNotifications();
    }, 10000);
    const onVisible = () => {
      if (!document.hidden) fetchNotifications();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [refreshSignal]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false);
    };
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDocClick);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onDocClick);
    };
  }, [open]);

  async function openNotification(item) {
    setOpen(false);
    if (!item.read) {
      setItems((prev) => prev.map((n) => (n.id === item.id ? { ...n, read: true } : n)));
      setUnread((u) => Math.max(0, u - 1));
      try {
        const csrf = getCookie('leet_csrf');
        const headers = csrf ? { 'X-CSRF-Token': csrf } : {};
        const res = await fetch(`/api/notifications/${item.id}/read`, { method: 'POST', headers });
        if (res.ok) {
          const data = await res.json();
          setUnread(data.unread ?? 0);
        }
      } catch {}
    }
    onSelectThread(item);
  }

  async function markAllRead() {
    try {
      const csrf = getCookie('leet_csrf');
      const headers = csrf ? { 'X-CSRF-Token': csrf } : {};
      await fetch('/api/notifications/read-all', { method: 'POST', headers });
      setItems((prev) => prev.map((n) => ({ ...n, read: true })));
      setUnread(0);
    } catch {}
  }

  return (
    <div className="notif-wrap" ref={wrapRef}>
      <button
        type="button"
        className="btn notif-btn"
        aria-label={`Notifications${unread ? ` (${unread} unread)` : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) fetchNotifications();
        }}
      >
        <Bell size={17} strokeWidth={1.85} aria-hidden="true" />
        {unread > 0 && <span className="notif-badge num">{unread}</span>}
      </button>

      {open && (
        <div className="notif-menu" role="menu" aria-label="Notifications">
          <div className="notif-head">
            <strong>Notifications</strong>
            <div className="row" style={{ gap: 8 }}>
              {unread > 0 && (
                <button type="button" className="crumb" onClick={markAllRead} style={{ fontSize: 12 }}>
                  Mark all read
                </button>
              )}
              {unread > 0 && <span className="sub num">{unread} unread</span>}
            </div>
          </div>
          {items.length === 0 ? (
            <p className="sub" style={{ margin: '6px 0' }}>No notifications yet.</p>
          ) : (
            <ul className="notif-list">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    role="menuitem"
                    className={`notif-item ${item.read ? 'is-read' : 'is-unread'}`}
                    onClick={() => openNotification(item)}
                  >
                    <span className="notif-title">{item.title}</span>
                    {item.meta?.ip && (
                      <span className="sub" style={{ fontSize: '0.78rem', display: 'block' }}>
                        {item.meta.browser} · {item.meta.os} · {item.meta.ip}
                      </span>
                    )}
                    <time className="notif-time">
                      {item.meta?.time_ist || new Date(item.time * 1000).toLocaleString()}
                    </time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
