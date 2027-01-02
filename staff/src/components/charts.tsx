import { useMediaQuery } from '@mui/material';
import dayjs from 'dayjs';
import { useState } from 'react';
import { Go } from './Go';
import { number, plural, short } from '../format';
import type { AssociationAdminData, AssociationRow, DeanData, Money } from '../types';

/** Below this share of fees collected, an association is drawn in orange. */
export const LOW_RATE = 70;
export const isLow = (rate: number | null) => rate !== null && rate < LOW_RATE;
export const usePhone = () => useMediaQuery('(max-width:860px)');

const mix = (from: string, to: string, share: number) =>
  `#${[1, 3, 5].map((at) => Math.round(parseInt(from.slice(at, at + 2), 16) * (1 - share) + parseInt(to.slice(at, at + 2), 16) * share).toString(16).padStart(2, '0')).join('')}`;

const LABELLED = 5;

/** Spread the largest associations around the ring so their labels don't meet. */
export function ringOrder(rows: AssociationRow[]) {
  const big = Math.min(LABELLED, rows.length);
  const order: (AssociationRow | null)[] = rows.map(() => null);
  for (let i = 0; i < big; i++) order[Math.floor(((i + 0.5) * rows.length) / big)] = rows[i];
  const rest = rows.slice(big);
  return order.map((row) => row ?? rest.shift()!);
}

/** The Campus Nexus swirl, with one arm for each association. */
export function NexusRing({ rows, linkFor }: { rows: AssociationRow[]; linkFor: (id: number) => string | undefined }) {
  const [active, setActive] = useState<AssociationRow | null>(null);
  const phone = usePhone();
  const arms = ringOrder(rows);
  const labelled = new Set(rows.slice(0, LABELLED).map((row) => row.id));
  const most = Math.max(1, ...rows.map((row) => row.members));
  const step = 360 / Math.max(arms.length, 1);
  const thin = Math.min(1, 24 / Math.max(arms.length, 1));
  const [cx, cy, inner] = [350, 290, 88];
  const at = (radius: number, angle: number) => [cx + radius * Math.cos(angle), cy + radius * Math.sin(angle)] as const;
  const radians = (degrees: number) => (degrees * Math.PI) / 180;
  return (
    <svg
      className="ring" viewBox={phone ? '112 55 476 490' : '-76 40 852 560'} role="group"
      aria-label={`${plural(rows.length, 'association')}. Longer arms have more active members. Orange arms have collected less than ${LOW_RATE}% of fees.`}
      onMouseLeave={() => setActive(null)}
    >
      {arms.map((row, index) => {
        const share = Math.sqrt(row.members / most);
        const length = 30 + share * 118;
        const width = (7 + 6 * share) * thin;
        const turn = index * step - 90;
        const sweep = (radius: number) => radians(turn - 34) + radians(46) * ((radius - inner) / 148) ** 0.8;
        const points = Array.from({ length: 17 }, (_, i) => at(inner + (length * i) / 16, sweep(inner + (length * i) / 16)));
        const color = isLow(row.rate) ? 'var(--warn)' : mix('#16d9b0', '#3b8cff', (Math.cos(radians(turn) - 0.6) + 1) / 2);
        const head = width * 0.72 + 1.5;
        const headRadius = inner + length + head + width * 0.5 + 4;
        const angle = sweep(headRadius);
        const [hx, hy] = at(headRadius, angle);
        const cos = Math.cos(angle);
        const [lx, ly] = at(headRadius + head + (Math.abs(cos) > 0.6 ? 12 : Math.abs(cos) > 0.25 ? 20 : 26), angle);
        const anchor = cos > 0.25 ? 'start' : cos < -0.25 ? 'end' : 'middle';
        const summary = `${row.name}: ${plural(row.members, 'member')}, ${row.rate === null ? 'nothing billed yet' : `${row.rate}% of fees collected`}`;
        const href = linkFor(row.id);
        return (
          <Go
            key={row.id} href={href} aria-label={summary} className={active && active.id !== row.id ? 'dim' : undefined}
            onMouseEnter={() => setActive(row)} onFocus={() => setActive(row)} onBlur={() => setActive(null)}
          >
            <path d={`M${points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L')}`} fill="none" stroke="transparent" strokeWidth={22} />
            <path className="arm" pathLength={1} d={`M${points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L')}`} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" />
            <circle cx={hx} cy={hy} r={head} fill={color} />
            {labelled.has(row.id) && (
              <g className="ring-label">
                <text x={lx} y={ly} textAnchor={anchor} fill="#fff" fontSize={16} fontWeight={700}>{row.name.length > 22 ? `${row.name.slice(0, 21)}…` : row.name}</text>
                <text x={lx} y={ly + 20} textAnchor={anchor} fill="var(--muted)" fontSize={15}>{plural(row.members, 'member')}</text>
              </g>
            )}
          </Go>
        );
      })}
      <g aria-hidden="true" textAnchor="middle">
        <text x={cx} y={cy + 8} fill="#fff" className="ring-count">{active ? number(active.members) : rows.length}</text>
        <text x={cx} y={cy + 32} fill="var(--muted)" fontSize={15}>{active ? (active.members === 1 ? 'member' : 'members') : rows.length === 1 ? 'association' : 'associations'}</text>
        {active && <text x={cx} y={cy + 52} fill={isLow(active.rate) ? 'var(--warn)' : 'var(--muted)'} fontSize={14}>{active.rate === null ? 'not billed' : `${active.rate}% paid`}</text>}
      </g>
    </svg>
  );
}

export function Sparkline({ values, low }: { values: number[]; low: boolean }) {
  const [least, most] = [Math.min(...values), Math.max(...values)];
  const points = values.map((value, i) => [i * 24 + 4, most === least ? 17 : 28 - ((value - least) / (most - least)) * 22] as const);
  const [x, y] = points[points.length - 1];
  const color = low ? 'var(--low)' : 'var(--accent)';
  return (
    <svg width={132} height={34} viewBox="0 0 132 34" role="img" aria-label={`From ${number(values[0])} to ${number(values[values.length - 1])} members in six months`}>
      <polyline points={points.map((p) => p.join(',')).join(' ')} fill="none" stroke={color} strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x} cy={y} r={4} fill={color} />
    </svg>
  );
}

function Ribbon({ from, to, height, x0, x1, fill }: { from: number; to: number; height: number; x0: number; x1: number; fill: string }) {
  const mid = (x0 + x1) / 2;
  return <path fill={fill} d={`M${x0} ${from}C${mid} ${from} ${mid} ${to} ${x1} ${to}V${to + height}C${mid} ${to + height} ${mid} ${from + height} ${x0} ${from + height}Z`} />;
}

/** Billed money, split into what came in and what is owed, then into spent and in hand. */
export function MoneyFlow({ money }: { money: Money }) {
  const phone = usePhone();
  const { collected, owed, spent, in_hand: inHand } = money;
  const label = `Of UGX ${number(money.billed)} billed, ${number(collected)} has been collected and ${number(owed)} is still owed. ${number(spent)} has been spent, leaving ${number(inHand)}.`;
  const over = inHand < 0;
  if (phone) {
    const most = Math.max(money.billed, collected, spent, 1);
    const bars = [
      ['billed', money.billed, 'var(--deep)'], ['collected', collected, 'var(--accent)'], ['still owed', owed, '#ff9d42'],
      ['spent', spent, '#4a5380'], [over ? 'overspent' : 'in hand', Math.abs(inHand), over ? 'var(--bad)' : '#16d9b0'],
    ] as const;
    return (
      <ul className="bars" aria-label={label}>
        {bars.map(([name, value, color]) => (
          <li key={name}><span>{name}</span><strong>{short(value)}</strong><i style={{ width: `${Math.max(1.5, (value / most) * 100)}%`, background: color }} /></li>
        ))}
      </ul>
    );
  }
  const scale = 286 / Math.max(collected + owed, spent, 1);
  const size = (value: number) => Math.max(value * scale, value > 0 ? 3 : 0);
  const [C, O, K] = [size(collected), size(owed), over ? 0 : size(inHand)];
  const S = over ? C : size(spent);
  // Small blocks put their label underneath, so gaps grow with them.
  const top = 10;
  const owedTop = top + C + 34;
  const handTop = top + S + 34;
  const block = (x: number, y: number, height: number, fill: string, ink: string, value: string, name: string) => {
    const inside = height >= 64;
    if (height >= 36 && !inside) {
      return (
        <g>
          <rect x={x} y={y} width={192} height={height} rx={16} fill={fill} />
          <text x={x + 24} y={y + height / 2 + 9} fill={ink} className="flow-value small">{value}</text>
          <text x={x + 104} y={y + height / 2 + 7} fill={ink} fontSize={15} fontWeight={600}>{name}</text>
        </g>
      );
    }
    return (
      <g>
        <rect x={x} y={y} width={192} height={height} rx={Math.min(16, height / 2)} fill={fill} />
        <text x={x + 24} y={inside ? y + 42 : y + height + 26} fill={inside ? ink : 'var(--ink)'} className="flow-value">{value}</text>
        <text x={inside ? x + 24 : x + 104} y={inside ? y + 65 : y + height + 26} fill={inside ? ink : 'var(--ink)'} fontSize={16} fontWeight={500}>{name}</text>
      </g>
    );
  };
  const height = Math.max(owedTop + O + (O < 64 ? 40 : 10), handTop + K + (K < 64 ? 40 : 10));
  return (
    <svg className="wide" viewBox={`0 0 1110 ${height}`} role="img" aria-label={label}>
      <Ribbon from={top} to={top} height={C} x0={172} x1={488} fill="var(--flow-in)" />
      <Ribbon from={top + C} to={owedTop} height={O} x0={172} x1={488} fill="var(--flow-owed)" />
      <Ribbon from={top} to={top} height={S} x0={644} x1={936} fill="var(--flow-out)" />
      {K > 0 && <Ribbon from={top + S} to={handTop} height={K} x0={644} x1={936} fill="var(--flow-hand)" />}
      {block(0, top, C + O, 'var(--deep)', '#fff', short(money.billed), 'billed')}
      {block(468, top, C, 'var(--accent)', 'var(--on-accent)', short(collected), 'collected')}
      {O > 0 && block(468, owedTop, O, '#ff9d42', '#2b1400', short(owed), 'still owed')}
      {block(918, top, S, '#4a5380', '#fff', short(spent), 'spent')}
      {K > 0 && block(918, handTop, K, '#16d9b0', '#04251e', short(inHand), 'in hand')}
      {over && <text x={942} y={top + S + 30} fill="var(--bad)" fontWeight={700} fontSize={16}>{short(-inHand)} more than came in</text>}
    </svg>
  );
}

interface Bubble { row: AssociationRow; x: number; y: number; r: number }

/** Place each association at its collection rate, stacking any that would overlap. */
export function placeBubbles(rows: AssociationRow[], xFor: (rate: number) => number): Bubble[] {
  const most = Math.max(1, ...rows.map((row) => row.members));
  const placed: Bubble[] = [];
  for (const row of [...rows].sort((a, b) => b.members - a.members)) {
    const r = 5 + Math.sqrt(row.members / most) * 35;
    const x = xFor(row.rate ?? 0);
    let y = 0;
    for (let offset = 0; ; offset += 2) {
      const fits = (test: number) => placed.every((other) => Math.hypot(other.x - x, other.y - test) >= other.r + r + 2);
      if (fits(-offset)) { y = -offset; break; }
      if (fits(offset)) { y = offset; break; }
    }
    placed.push({ row, x, y, r });
  }
  return placed;
}

export function CollectionSpread({ rows, linkFor }: { rows: AssociationRow[]; linkFor: (id: number) => string | undefined }) {
  const phone = usePhone();
  const [active, setActive] = useState<number | null>(null);
  const billed = rows.filter((row) => row.rate !== null);
  if (phone) {
    return (
      <ul className="bars">
        {[...billed].sort((a, b) => a.rate! - b.rate!).slice(0, 8).map((row) => (
          <li key={row.id}>
            <span><Go href={linkFor(row.id)}>{row.name}</Go></span><strong>{row.rate}%</strong>
            <i style={{ width: `${Math.max(1.5, row.rate!)}%`, background: isLow(row.rate) ? '#ff9d42' : 'var(--accent)' }} />
          </li>
        ))}
      </ul>
    );
  }
  const floor = Math.min(50, Math.floor(Math.min(...billed.map((row) => row.rate!)) / 10) * 10);
  const xFor = (rate: number) => 60 + ((rate - floor) / (100 - floor)) * 990;
  const bubbles = placeBubbles(billed, xFor);
  const named = new Set(rows.slice(0, 5).map((row) => row.id));
  const top = Math.min(...bubbles.map((b) => b.y - b.r));
  const bottom = Math.max(...bubbles.map((b) => b.y + b.r));
  // Names share one row under the chart, nudged apart where circles are close.
  const names = bubbles.filter((b) => named.has(b.row.id)).sort((a, b) => a.x - b.x)
    .map((bubble) => ({ ...bubble, labelX: bubble.x, half: Math.min(bubble.row.name.length, 24) * 4.6 + 10 }));
  names.forEach((name, i) => {
    const from = i ? names[i - 1].labelX + names[i - 1].half : 0;
    name.labelX = Math.max(name.labelX, from + name.half);
  });
  for (let i = names.length - 1, edge = 1110; i >= 0; i--) {
    names[i].labelX = Math.min(names[i].labelX, edge - names[i].half);
    edge = names[i].labelX - names[i].half;
  }
  const axis = bottom + 78;
  const ticks = Array.from({ length: (100 - floor) / 10 + 1 }, (_, i) => floor + i * 10);
  const focus = bubbles.find((b) => b.row.id === active);
  return (
    <svg className="wide" viewBox={`0 ${top - 34} 1110 ${axis + 32 - top + 34}`} role="group" aria-label="Share of fees collected by each association. Bigger circles have more members." onMouseLeave={() => setActive(null)}>
      {names.map((b) => <line key={b.row.id} x1={b.x} x2={b.labelX} y1={b.y} y2={bottom + 30} stroke="var(--ink)" strokeWidth={1.2} />)}
      {bubbles.map((b) => {
        const big = named.has(b.row.id);
        const low = isLow(b.row.rate);
        return (
          <Go key={b.row.id} href={linkFor(b.row.id)} aria-label={`${b.row.name}: ${b.row.rate}% collected, ${plural(b.row.members, 'member')}`} onMouseEnter={() => setActive(b.row.id)} onFocus={() => setActive(b.row.id)} onBlur={() => setActive(null)}>
            <circle cx={b.x} cy={b.y} r={b.r} fill={low ? (big ? '#ff9d42' : 'var(--bubble-low)') : big ? 'var(--accent)' : 'var(--bubble)'} stroke="var(--paper)" strokeWidth={1.5} />
            {b.r >= 22 && <text x={b.x} y={b.y + 6} textAnchor="middle" fill={low ? '#2b1400' : big ? 'var(--on-accent)' : '#fff'} fontSize={b.r > 27 ? 17 : 14} fontWeight={800}>{b.row.rate}%</text>}
          </Go>
        );
      })}
      {names.map((b) => <text key={b.row.id} x={b.labelX} y={bottom + 48} textAnchor="middle" fontSize={16} fontWeight={700} fill="var(--ink)" className="halo">{b.row.name.length > 24 ? `${b.row.name.slice(0, 23)}…` : b.row.name}</text>)}
      <line x1={20} x2={1090} y1={axis} y2={axis} stroke="var(--ink)" strokeWidth={1.5} />
      {ticks.map((tick) => <text key={tick} x={xFor(tick)} y={axis + 24} textAnchor="middle" fontSize={15} fill="var(--quiet)">{tick}%</text>)}
      {focus && !named.has(focus.row.id) && (
        <text x={Math.min(Math.max(focus.x, 130), 980)} y={focus.y - focus.r - 9} textAnchor="middle" fontSize={15} fontWeight={700} fill="var(--ink)" className="halo">{focus.row.name}, {focus.row.rate}%</text>
      )}
    </svg>
  );
}

const STRIP = [['var(--deep)', '#fff'], ['#1b45b8', '#fff'], ['#3b8cff', '#04123f'], ['#8db8ff', '#04123f'], ['#16d9b0', '#04251e'], ['#dfe4f3', '#0a1033']];

export function FacultyStrip({ rows }: { rows: DeanData['faculties'] }) {
  const shown = rows.length > STRIP.length
    ? [...rows.slice(0, STRIP.length - 1), { name: 'Other faculties', members: rows.slice(STRIP.length - 1).reduce((sum, row) => sum + row.members, 0) }]
    : rows;
  return (
    <ul className="strip">
      {shown.map((row, index) => (
        <li key={row.name} style={{ flexGrow: row.members, background: STRIP[index][0], color: STRIP[index][1] }}>
          <strong>{number(row.members)}</strong><span>{row.name.replace(/^Faculty of /, '')}</span>
        </li>
      ))}
    </ul>
  );
}

const DOT_LIMIT = 480;

/** One dot for each billed member, or for a fixed number of them in very large associations. */
export function MemberDots({ paid, part, unpaid }: AssociationAdminData['billed_members']) {
  const phone = usePhone();
  const total = paid + part + unpaid;
  const each = Math.ceil(total / DOT_LIMIT);
  const count = (value: number) => Math.round(value / each);
  const dots = [...Array(count(paid)).fill('paid'), ...Array(count(part)).fill('part'), ...Array(count(unpaid)).fill('unpaid')] as string[];
  const across = phone ? 16 : Math.max(20, Math.min(40, Math.ceil(Math.sqrt(dots.length * 2.6))));
  const rows = Math.ceil(dots.length / across);
  return (
    <>
      <div className="dots-title">{each === 1 ? 'Each dot is a member' : `Each dot is ${each} members`}</div>
      <svg className="dots" viewBox={`0 0 ${across * 22} ${Math.max(rows, 1) * 22}`} role="img" aria-label={`${plural(total, 'member')} billed: ${paid} paid in full, ${part} part paid, ${unpaid} not paid yet`}>
        {dots.map((state, i) => {
          // Filled column by column, so the paid share reads from left to right.
          const [x, y] = [Math.floor(i / rows) * 22 + 11, (i % rows) * 22 + 11];
          if (state === 'paid') return <circle key={i} cx={x} cy={y} r={7.5} fill="var(--hi)" />;
          return (
            <g key={i}>
              {state === 'part' && <path d={`M${x - 7} ${y}a7 7 0 0 0 14 0Z`} fill="var(--hi)" />}
              <circle cx={x} cy={y} r={6.7} fill="none" stroke="var(--muted)" strokeWidth={1.6} />
            </g>
          );
        })}
      </svg>
    </>
  );
}

/** Money in above the month names, money out below them. */
export function MonthlyMoney({ months }: { months: AssociationAdminData['months'] }) {
  const most = Math.max(1, ...months.flatMap((month) => [month.in, month.out]));
  const size = (value: number) => (value > 0 ? Math.max(3, (value / most) * 118) : 0);
  return (
    <ol className="months">
      {months.map((month) => (
        <li key={month.month} aria-label={`${dayjs(month.month).format('MMMM')}: ${number(month.in)} in, ${number(month.out)} out`}>
          <div className="in"><b>{month.in ? short(month.in) : '0'}</b><i style={{ height: size(month.in) }} /></div>
          <span>{dayjs(month.month).format('MMM')}</span>
          <div className="out"><i style={{ height: size(month.out) }} /><b>{month.out ? short(month.out) : '0'}</b></div>
        </li>
      ))}
    </ol>
  );
}
