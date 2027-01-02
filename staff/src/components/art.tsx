import type { ReactNode } from 'react';

export type Kind = 'vote' | 'hack' | 'moot' | 'health' | 'career' | 'sport' | 'dinner' | 'talk' | 'faith' | 'guild';

/** Events have no picture of their own, so the artwork follows the words in the title. */
const WORDS: [Kind, RegExp][] = [
  ['vote', /\b(elections?|vote|voting|polls?)\b/i],
  ['faith', /\b(iftar|eid|ramadh?an|juma\w*|qur'?an|quran|dawah|islamic|prayers?|mawlid|maulid)\b/i],
  ['hack', /\b(hack\w*|cod(e|ing|ers?)|tech|programming|robotics|computing|developers?)\b/i],
  ['moot', /\b(moot|law|legal|debates?|court|justice)\b/i],
  ['health', /\b(health|blood|medical|clinic|wellness|first aid)\b/i],
  ['career', /\b(careers?|jobs?|internships?|business|entrepreneur\w*|trade|expo)\b/i],
  ['sport', /\b(sports?|football|soccer|games?|tournament|league|marathon|run|netball|basketball|match)\b/i],
  ['dinner', /\b(dinner|gala|lunch|party|luncheon|reception|bazaar|feast)\b/i],
  ['talk', /\b(seminar|workshop|talk|lecture|conference|symposium|training|webinar)\b/i],
];
export const kindOf = (title: string): Kind => WORDS.find(([, words]) => words.test(title))?.[0] ?? 'guild';

/** Poster background and text colour. */
export const POSTER: Record<Kind, [string, string]> = {
  vote: ['#16d9b0', '#04123f'], hack: ['var(--deep)', '#ffffff'], moot: ['#f8d9dd', '#3a0b17'], health: ['#ffe3dd', '#3c0d08'],
  career: ['#fff0d9', '#2b1400'], sport: ['#bdf3df', '#04251e'], dinner: ['#ffe0bd', '#3c1a00'], talk: ['#dce7ff', '#04123f'],
  faith: ['#0b4f45', '#ffffff'], guild: ['#1b45b8', '#ffffff'],
};

const DRAWINGS: Record<Exclude<Kind, 'vote'>, ReactNode> = {
  hack: (
    <>
      <path d="M84 62L34 112l50 50M116 62l50 50-50 50" fill="none" stroke="#3B8CFF" strokeWidth="24" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="100" cy="112" r="13" fill="#16D9B0" />
    </>
  ),
  moot: (
    <>
      <path d="M100 44v130M62 176h76M36 66h128" stroke="#3A0B17" strokeWidth="13" strokeLinecap="round" />
      <path d="M6 110h62a31 31 0 0 1-62 0ZM132 110h62a31 31 0 0 1-62 0Z" fill="#8E1F35" />
      <path d="M37 68L10 110M37 68l27 42M163 68l-27 42M163 68l27 42" stroke="#3A0B17" strokeWidth="4" />
      <circle cx="100" cy="42" r="13" fill="#8E1F35" />
    </>
  ),
  health: (
    <>
      <path d="M100 176C18 122 22 56 66 54c20-1 30 14 34 24 4-10 14-25 34-24 44 2 48 68-34 122Z" fill="#E2483D" />
      <path d="M24 116h46l14-28 24 52 14-24h54" fill="none" stroke="#fff" strokeWidth="10" strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  career: (
    <>
      <path d="M8 180v-34h46v-34h46V78h46V44h46v136Z" fill="#FF9D42" />
      <circle cx="76" cy="58" r="15" fill="#070B3A" />
      <path d="M62 112V92a14 14 0 0 1 28 0v20Z" fill="#070B3A" />
    </>
  ),
  guild: (
    <>
      <circle cx="50" cy="74" r="17" fill="#3B8CFF" />
      <path d="M21 126a29 29 0 0 1 58 0Z" fill="#3B8CFF" />
      <circle cx="100" cy="66" r="17" fill="#16D9B0" />
      <path d="M71 118a29 29 0 0 1 58 0Z" fill="#16D9B0" />
      <circle cx="150" cy="74" r="17" fill="#3B8CFF" />
      <path d="M121 126a29 29 0 0 1 58 0Z" fill="#3B8CFF" />
      <circle cx="26" cy="124" r="17" fill="#fff" />
      <path d="M-3 176a29 29 0 0 1 58 0Z" fill="#fff" />
      <circle cx="76" cy="122" r="17" fill="#AAB4E4" />
      <path d="M47 174a29 29 0 0 1 58 0Z" fill="#AAB4E4" />
      <circle cx="126" cy="122" r="17" fill="#fff" />
      <path d="M97 174a29 29 0 0 1 58 0Z" fill="#fff" />
      <circle cx="176" cy="124" r="17" fill="#AAB4E4" />
      <path d="M147 176a29 29 0 0 1 58 0Z" fill="#AAB4E4" />
    </>
  ),
  sport: (
    <>
      <circle cx="100" cy="108" r="66" fill="#fff" stroke="#04251E" strokeWidth="8" />
      <path d="M100 78l29 21-11 34H82L71 99Z" fill="#04251E" />
      <path d="M100 78V44M129 99l34-10M118 133l20 28M82 133l-20 28M71 99L37 89" stroke="#04251E" strokeWidth="8" strokeLinecap="round" />
    </>
  ),
  dinner: (
    <>
      <circle cx="100" cy="112" r="58" fill="#fff" />
      <circle cx="100" cy="112" r="38" fill="#FFD9B3" />
      <path d="M22 52v40a14 14 0 0 0 28 0V52M36 52v124M168 52c-16 12-18 44-10 62h10v62" fill="none" stroke="#3C1A00" strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  talk: (
    <>
      <rect x="74" y="34" width="52" height="92" rx="26" fill="#1B45B8" />
      <path d="M50 98a50 50 0 0 0 100 0M100 148v32M70 180h60" fill="none" stroke="#04123F" strokeWidth="11" strokeLinecap="round" />
      <path d="M88 62h24M88 82h24" stroke="#8DB8FF" strokeWidth="7" strokeLinecap="round" />
    </>
  ),
  faith: (
    <>
      <path d="M128 46a66 66 0 1 0 40 96 54 54 0 1 1-40-96Z" fill="#F5BC4B" />
      <path d="M150 72l6 15 16 1-12 10 4 16-14-9-14 9 4-16-12-10 16-1Z" fill="#fff" />
    </>
  ),
};

function BallotBox() {
  return (
    <svg viewBox="0 0 460 380" preserveAspectRatio="xMaxYMax meet">
      <ellipse cx="250" cy="362" rx="205" ry="14" fill="#0DB592" />
      <g transform="rotate(-9 250 110)">
      <rect x="180" y="14" width="150" height="190" rx="8" fill="#fff" />
      <circle cx="236" cy="62" r="13" fill="none" stroke="#070B3A" strokeWidth="5" />
      <path d="M264 62h44M264 106h44" stroke="#070B3A" strokeWidth="7" strokeLinecap="round" />
      <circle cx="236" cy="106" r="15" fill="#1B55E2" />
      <path d="M229 106l5 6 10-12" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <path d="M78 172h344l-26-38H104Z" fill="#1B55E2" />
      <path d="M150 148h200l6 12H144Z" fill="#050829" />
      <path d="M78 172h344v176a14 14 0 0 1-14 14H92a14 14 0 0 1-14-14Z" fill="#070B3A" />
      <path d="M330 172h92v176a14 14 0 0 1-14 14h-78Z" fill="#050829" />
      <g fill="none" stroke="#16D9B0" strokeWidth="15" strokeLinecap="round">
      <path d="M172 290a42 42 0 0 1 28-62" />
      <path d="M222 226a42 42 0 0 1 30 62" />
      <path d="M240 302a42 42 0 0 1-54 4" />
      </g>
      <circle cx="164" cy="226" r="9" fill="#16D9B0" />
      <circle cx="262" cy="238" r="9" fill="#16D9B0" />
      <circle cx="212" cy="330" r="9" fill="#16D9B0" />
    </svg>
  );
}

export function Art({ kind }: { kind: Kind }) {
  if (kind === 'vote') return <BallotBox />;
  return <svg viewBox="0 20 200 170">{DRAWINGS[kind]}</svg>;
}
