/**
 * @file sw.js
 * @description Service Worker do PWA Hub Financeiro para cache exclusivo do shell estático.
 * REGRA DE SEGURANÇA: endpoints financeiros sensíveis (/api/*, /auth/* e Pluggy) NUNCA são armazenados em cache offline.
 */

const CACHE_NAME = 'hub-financeiro-shell-v2';
// Lista de recursos estáticos essenciais para inicialização do shell da aplicação
const STATIC_SHELL_ASSETS = [
  '/',
  '/index.html',
  '/manifest.json',
  '/icon-192.png',
  '/icon-512.png',
  '/apple-touch-icon.png'
];

// Evento de instalação: pré-carrega o shell estático e ativa imediatamente o novo worker
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(STATIC_SHELL_ASSETS);
    }).then(() => self.skipWaiting())
  );
});

// Evento de ativação: remove caches antigos de versões anteriores do shell
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim())
  );
});

// Interceptador de requisições: aplica política de segurança e estratégias de cache por tipo de recurso
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // 1. REGRA DE SEGURANÇA: nunca interceptar ou fazer cache de chamadas à API, autenticação, Pluggy ou métodos não-GET
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/auth/') ||
    url.hostname.includes('pluggy.ai') ||
    event.request.method !== 'GET'
  ) {
    return; // Segue diretamente para a rede
  }

  // 2. Fallback de navegação SPA: tenta rede primeiro e recorre ao index.html em caso de falha
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request).catch(() => caches.match('/index.html'))
    );
    return;
  }

  // 3. Recursos estáticos: estratégia Cache-First com fallback para rede e atualização oportunista
  if (
    url.pathname.startsWith('/assets/') ||
    url.pathname.endsWith('.js') ||
    url.pathname.endsWith('.css') ||
    url.pathname.endsWith('.png') ||
    url.pathname.endsWith('.svg') ||
    url.pathname.endsWith('.woff2') ||
    url.pathname.endsWith('.ttf')
  ) {
    event.respondWith(
      caches.match(event.request).then((cachedResponse) => {
        if (cachedResponse) {
          return cachedResponse;
        }
        return fetch(event.request).then((networkResponse) => {
          if (networkResponse && networkResponse.status === 200 && networkResponse.type === 'basic') {
            const responseToCache = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(event.request, responseToCache);
            });
          }
          return networkResponse;
        });
      })
    );
    return;
  }
});
