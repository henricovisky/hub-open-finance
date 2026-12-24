/**
 * @file browser.ts
 * @description Inicializa o Service Worker do Mock Service Worker (MSW) para interceptação de requisições no navegador em modo de desenvolvimento/testes.
 */
import { setupWorker } from 'msw/browser';
import { handlers } from './handlers';

/** Instância do worker MSW configurada com os handlers de mock da API. */
export const worker = setupWorker(...handlers);
