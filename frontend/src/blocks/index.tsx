import type { Block, Run } from '../types'
import { Chart } from './Chart'
import { Flow } from './Flow'
import { Graph } from './Graph'
import { Heatmap } from './Heatmap'
import { Gauge, Keys, KV, Menu, News, Quote, Text, Upload } from './Misc'
import { Plot } from './Plot'
import { Rank } from './Rank'
import { Surface } from './Surface'
import { Table } from './Table'
import { Treemap } from './Treemap'
import { WorldMap } from './WorldMap'

type Props = { blocks: Block[]; live: string[]; run: Run; reload: () => void }

/** Draws each block by type. A new block type needs one component and one case here. */
export function Blocks({ blocks, live, run, reload }: Props) {
  let n = 1
  return blocks.map((b, i) => {
    switch (b.type) {
      case 'table': return <Table key={i} block={b} run={run} live={live} />
      case 'chart': return <Chart key={i} block={b} />
      case 'plot': return <Plot key={i} block={b} />
      case 'heatmap': return <Heatmap key={i} block={b} run={run} />
      case 'kv': return <KV key={i} block={b} />
      case 'quote': return <Quote key={i} block={b} />
      case 'gauge': return <Gauge key={i} block={b} />
      case 'text': return <Text key={i} block={b} />
      case 'news': return <News key={i} block={b} run={run} />
      case 'surface': return <Surface key={i} block={b} />
      case 'graph': return <Graph key={i} block={b} run={run} />
      case 'treemap': return <Treemap key={i} block={b} run={run} />
      case 'map': return <WorldMap key={i} block={b} run={run} />
      case 'flow': return <Flow key={i} block={b} />
      case 'rank': return <Rank key={i} block={b} run={run} />
      case 'keys': return <Keys key={i} block={b} reload={reload} />
      case 'upload': return <Upload key={i} block={b} run={run} />
      case 'menu': {
        const first = n
        n += b.items.length
        return <Menu key={i} block={b} run={run} first={first} />
      }
      default: return <p key={i} className="muted pad">This version cannot draw a “{b.type}” block.</p>
    }
  })
}
