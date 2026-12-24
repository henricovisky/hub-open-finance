/**
 * @file format.ts
 * @description Funções puras de formatação financeira (BRL completo e compacto), percentuais, pontos percentuais e mascaramento de privacidade.
 */

/**
 * Formata um valor numérico ou string em Real brasileiro (R$ 0,00),
 * retornando máscara fixa quando o modo privacidade (`hideValues`) está ativo.
 */
export function formatMoney(
  value: number | string | null | undefined,
  hideValues: boolean = false
): string {
  if (hideValues) return '••••••';
  if (value === null || value === undefined || value === '') return 'R$ 0,00';

  const num = typeof value === 'number' ? value : parseFloat(String(value).replace(',', '.'));
  if (isNaN(num)) return 'R$ 0,00';

  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

/**
 * Formata valores monetários de forma abreviada (ex.: R$ 1,5k ou R$ 2,3M) para eixos e rótulos de gráficos.
 */
export function formatCompactMoney(
  value: number | string | null | undefined,
  hideValues: boolean = false
): string {
  if (hideValues) return '••••';
  if (value === null || value === undefined || value === '') return 'R$ 0';

  const num = typeof value === 'number' ? value : parseFloat(String(value).replace(',', '.'));
  if (isNaN(num)) return 'R$ 0';

  if (Math.abs(num) >= 1_000_000) {
    return `R$ ${(num / 1_000_000).toFixed(1).replace('.', ',')}M`;
  }
  if (Math.abs(num) >= 1_000) {
    return `R$ ${(num / 1_000).toFixed(1).replace('.', ',')}k`;
  }

  return formatMoney(num, false);
}

/** Formata um número como percentual com uma casa decimal e vírgula brasileira (ex.: 12,5%). */
export function formatPercent(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '0,0%';
  const num = typeof value === 'number' ? value : parseFloat(String(value));
  if (isNaN(num)) return '0,0%';
  return `${num.toFixed(1).replace('.', ',')}%`;
}

/** Formata variações em pontos percentuais com sinal explícito quando positivo (ex.: +2,4 p.p.). */
export function formatPP(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '0,0 p.p.';
  const num = typeof value === 'number' ? value : parseFloat(String(value));
  if (isNaN(num)) return '0,0 p.p.';
  return `${num > 0 ? '+' : ''}${num.toFixed(1).replace('.', ',')} p.p.`;
}

/**
 * Mascara ocorrências de valores monetários em texto livre (ex.: headlines, alertas, resumo Telegram)
 * quando o modo privacidade (`hideValues`) estiver ativo.
 */
export function maskCurrencyInText(
  text: string | null | undefined,
  hideValues: boolean = false
): string {
  if (!text) return '';
  if (!hideValues) return text;
  return text.replace(/R\$\s?-?[\d.,]+/g, 'R$ •••••');
}
