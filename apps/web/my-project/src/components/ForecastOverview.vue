<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowDownRight, ArrowUpRight, Wallet } from 'lucide-vue-next'
import gsap from 'gsap'
import { money, type Message } from '../api/types'

const props = defineProps<{ data: Message<'forecast'>['data'] }>()
const root = ref<HTMLElement>()
const amounts = ref<string[]>([])
const kpis = computed(() => [
  {
    label: 'Текущий баланс',
    amount: props.data.balance,
    date: props.data.asOf.slice(0, 10),
    icon: Wallet,
  },
  {
    label: props.data.remaining.startsWith('-') ? 'Прогноз дефицита' : 'Остаток к концу периода',
    amount: props.data.remaining,
    date: props.data.until,
    icon: ArrowDownRight,
  },
  ...(props.data.incomeScenario
    ? [
        {
          label: 'Остаток с поступлениями',
          amount: props.data.incomeScenario.remaining,
          date: props.data.until,
          icon: ArrowUpRight,
        },
      ]
    : []),
])
const expenses = computed(() => {
  const ordered = [...props.data.items].sort((a, b) => a.date.localeCompare(b.date))
  return ordered.map((item, index) => ({ ...item, number: Number(item.amount), index }))
})
const segments = computed(() => {
  const total = expenses.value.reduce((sum, item) => sum + item.number, 0)
  if (total <= 0) return []
  let offset = 0
  return expenses.value
    .filter((item) => item.number > 0)
    .map((item) => {
      const share = (item.number * 100) / total
      const segment = {
        ...item,
        offset,
        size: expenses.value.length > 1 ? Math.max(share * 0.7, share - 0.9) : share,
      }
      offset += share
      return segment
    })
})
const plot = computed(() => {
  const max = Math.max(1, ...expenses.value.map((item) => item.number))
  const count = expenses.value.length
  const points = expenses.value.map((item, i) => ({
    ...item,
    x: count === 1 ? 224 : 16 + (416 * i) / (count - 1),
    y: 128 - (item.number * 103) / max,
  }))
  return {
    points,
    line: points.map((point, i) => (i ? 'L' : 'M') + point.x + ' ' + point.y).join(' '),
    ticks: [...new Set(points.map((point) => point.date))],
  }
})
const tone = (index: number) => 'var(--plot-' + ((index % 5) + 1) + ')'
let motion: gsap.MatchMedia | undefined
onMounted(() => {
  motion = gsap.matchMedia(root.value)
  motion.add('(prefers-reduced-motion: no-preference)', () => {
    const timeline = gsap.timeline({ defaults: { ease: 'power2.out' } })
    timeline.from(
      '.forecast-kpi',
      { opacity: 0, y: 8, duration: 0.32, stagger: 0.06, clearProps: 'opacity,transform' },
      0,
    )
    kpis.value.forEach(({ amount }, index) => {
      const value = Number(amount)
      if (!Number.isFinite(value)) return
      const counter = { value: 0 }
      const precision = Math.min(10, amount.split('.')[1]?.length ?? 0)
      amounts.value[index] = (0).toFixed(precision)
      timeline.to(
        counter,
        {
          value,
          duration: 0.55,
          ease: 'power2.out',
          onUpdate: () => {
            amounts.value[index] = counter.value.toFixed(precision)
          },
          onComplete: () => {
            amounts.value[index] = amount
          },
        },
        0.05 + index * 0.06,
      )
    })
    if (plot.value.points.length > 1) {
      timeline.fromTo(
        '.forecast-line',
        { attr: { 'stroke-dashoffset': 1 } },
        { attr: { 'stroke-dashoffset': 0 }, duration: 0.58 },
        0.1,
      )
    }
    if (plot.value.points.length)
      timeline.from('.plot-dot', { opacity: 0, duration: 0.22, stagger: { amount: 0.12 } }, 0.36)
    if (segments.value.length) {
      timeline.from(
        '.forecast-segment',
        {
          attr: { 'stroke-dasharray': '0 100' },
          duration: 0.55,
          stagger: { amount: 0.14 },
        },
        0.1,
      )
    }
    if (expenses.value.length) {
      timeline.from(
        '.forecast-legend',
        { y: 4, opacity: 0, duration: 0.26, stagger: 0.05, clearProps: 'opacity,transform' },
        0.26,
      )
    }
    return () => {
      amounts.value = []
    }
  })
})
onBeforeUnmount(() => motion?.revert())
</script>

<template>
  <div ref="root" class="forecast-overview">
    <div class="forecast-kpis">
      <section v-for="(kpi, i) in kpis" :key="kpi.label" class="details forecast-kpi">
        <div class="kpi-label">
          <component :is="kpi.icon" :size="17" aria-hidden="true" />{{ kpi.label }}
        </div>
        <strong aria-hidden="true">{{ money(amounts[i] ?? kpi.amount, data.currency) }}</strong>
        <span class="sr-only">{{ money(kpi.amount, data.currency) }}</span>
        <time :datetime="kpi.date">{{ kpi.date }}</time>
      </section>
    </div>
    <div v-if="expenses.length" class="forecast-charts">
      <figure class="details plot-card">
        <figcaption>
          <h2>Списания по датам</h2>
          <p>Каждая точка — отдельное списание в прогнозе.</p>
        </figcaption>
        <svg viewBox="0 0 448 144" aria-hidden="true">
          <path class="plot-grid" d="M16 25H432 M16 76H432 M16 128H432" />
          <path
            v-if="plot.points.length > 1"
            class="forecast-line"
            :d="plot.line"
            pathLength="1"
            stroke-dasharray="1"
            stroke-dashoffset="0"
          />
          <circle
            v-for="point in plot.points"
            :key="point.index"
            class="plot-dot"
            :cx="point.x"
            :cy="point.y"
            r="4"
          >
            <title>{{ point.date }} · {{ money(point.amount, data.currency) }}</title>
          </circle>
        </svg>
        <div class="forecast-legend plot-dates" aria-hidden="true">
          <span v-for="date in plot.ticks" :key="date">{{ date }}</span>
        </div>
      </figure>
      <figure class="details plot-card">
        <figcaption>
          <h2>Структура списаний</h2>
          <p>Доли известных списаний из прогноза.</p>
        </figcaption>
        <div class="donut-layout">
          <div class="donut">
            <svg viewBox="0 0 112 112" aria-hidden="true">
              <circle class="donut-track" cx="56" cy="56" r="43" />
              <circle
                v-for="segment in segments"
                :key="segment.index"
                class="forecast-segment"
                cx="56"
                cy="56"
                r="43"
                pathLength="100"
                transform="rotate(-90 56 56)"
                :stroke="tone(segment.index)"
                :stroke-dasharray="segment.size + ' 100'"
                :stroke-dashoffset="-segment.offset"
              />
            </svg>
            <span aria-hidden="true">{{ expenses.length }}</span>
          </div>
          <ul class="forecast-legend expense-legend">
            <li v-for="expense in expenses" :key="expense.index">
              <i :style="{ backgroundColor: tone(expense.index) }" aria-hidden="true"></i>
              <span>{{ expense.label || expense.date }}</span>
              <strong>{{ money(expense.amount, data.currency) }}</strong>
            </li>
          </ul>
        </div>
      </figure>
    </div>
  </div>
</template>

<style scoped>
.forecast-overview {
  margin-block: 18px;
}
.forecast-kpis,
.forecast-charts {
  display: grid;
  gap: 12px;
}
.forecast-kpis {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 185px), 1fr));
}
.forecast-charts {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  margin-top: 12px;
}
.forecast-kpi,
.plot-card {
  margin: 0;
  min-width: 0;
}
.kpi-label {
  display: flex;
  gap: 8px;
  align-items: center;
  color: var(--green);
  font-size: 13px;
  font-weight: 650;
}
.kpi-label svg {
  flex: none;
}
.forecast-kpi strong {
  display: block;
  font-size: clamp(21px, 3vw, 32px);
  font-weight: 670;
  letter-spacing: -0.045em;
  margin: 7px 0 2px;
}
.forecast-kpi time,
.plot-dates {
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.plot-card > svg {
  display: block;
  width: 100%;
  height: auto;
}
.plot-grid,
.forecast-line {
  fill: none;
  stroke: var(--line);
}
.forecast-line {
  stroke: var(--accent);
  stroke-width: 3;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.plot-dot {
  fill: var(--surface);
  stroke: var(--accent);
  stroke-width: 2;
}
.plot-dates {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 10px;
  justify-content: space-between;
}
.donut-layout {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}
.donut {
  position: relative;
  width: min(100%, 110px);
  flex: none;
}
.donut svg {
  width: 100%;
}
.donut span {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  font-size: 24px;
  font-weight: 650;
}
.donut-track,
.forecast-segment {
  fill: none;
  stroke-width: 10;
}
.donut-track {
  stroke: var(--line);
}
.expense-legend {
  flex: 1 1 155px;
  min-width: 0;
  display: grid;
  gap: 8px;
}
.expense-legend li {
  display: grid;
  grid-template-columns: 8px minmax(0, 1fr) auto;
  align-items: center;
  gap: 7px;
  font-size: 12px;
}
.expense-legend i {
  height: 8px;
  border-radius: 50%;
}
.expense-legend strong {
  font-weight: 630;
}
@media (max-width: 760px) {
  .forecast-charts {
    grid-template-columns: 1fr;
  }
}
</style>
