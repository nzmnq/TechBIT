export interface ComparisonRow {
  criterion: string;
  hand: string;
  pyrometer: string;
  tpms: string;
  continuous: string;
}

export const COMPARISON_ROWS_UK: ComparisonRow[] = [
  {
    criterion: 'Працює під час руху',
    hand: 'Ні, лише на зупинці або стоянці',
    pyrometer: 'Ні, водій має зупинитися й обійти зчіпку',
    tpms: 'Так, передає тиск і температуру повітря в шині на ходу',
    continuous: 'Так, рамний модуль безперервно вимірює температуру й вібрацію чотирьох коліс під час руху',
  },
  {
    criterion: 'Бачить заклинене гальмо й перегрів ступиці',
    hand: 'Лише коли колесо вже гаряче на момент зупинки',
    pyrometer: 'Так, якщо водій встиг перевірити колесо до поломки',
    tpms: 'Опосередковано й із затримкою: датчик стоїть у камері шини та міряє повітря всередині, а не саму ступицю чи супорт; вібрацію підшипника не бачить',
    continuous: 'Так, виносні датчики стоять біля колісних вузлів, а модуль порівнює ліве й праве колесо в парі за температурою й вібрацією',
  },
  {
    criterion: 'Залежить від уважності водія',
    hand: 'Повністю залежить від звички водія обходити машину в дощ, сніг і вночі',
    pyrometer: 'Повністю залежить від того, чи водій вийшов і проміряв усі колеса',
    tpms: 'Ні, попереджає на екрані в кабіні автоматично',
    continuous: 'Ні, модулі самі визначають перегрів, подають сигнал на екран 3,5" зі звуком і пишуть журнал на карту пам’яті',
  },
  {
    criterion: 'Працює на причепі, який перечіплюють',
    hand: 'Так, якщо водій перевіряє причіп на стоянці',
    pyrometer: 'Так, але треба щоразу обходити причіп вручну',
    tpms: 'Залежить від реалізації; часто потребує переприв’язки або окремого приймача',
    continuous: 'Так, модуль причепа напряму без дротів передає дані в кабіну — водій просто обирає свій причіп на екрані',
  },
];

interface ComparisonTableProps {
  caption?: string;
}

export function ComparisonTable({
  caption = 'Порівняння чотирьох способів контролю перегріву коліс на тягачі та напівпричепі',
}: ComparisonTableProps) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-[#e2dfd7] bg-white shadow-xs">
      <table className="w-full min-w-[740px] border-collapse text-left text-[15px]">
        <caption className="border-b border-[#e2dfd7] bg-[#f8f7f4] px-5 py-3.5 text-left text-sm font-semibold text-[#475261]">
          {caption}
        </caption>
        <thead>
          <tr className="border-b border-[#e2dfd7] bg-[#f0eee8] text-sm font-semibold text-[#141920]">
            <th scope="col" className="w-[20%] px-4 py-3.5">
              Властивість
            </th>
            <th scope="col" className="w-[18%] px-4 py-3.5">
              Рука на ступицю на стоянці
            </th>
            <th scope="col" className="w-[18%] px-4 py-3.5">
              Пірометр
            </th>
            <th scope="col" className="w-[22%] px-4 py-3.5">
              Датчики тиску в шинах
            </th>
            <th scope="col" className="w-[22%] bg-[#fff2eb] px-4 py-3.5 text-[#9a3412]">
              Постійний контроль температури й вібрації
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#e2dfd7] text-[#2d3642]">
          {COMPARISON_ROWS_UK.map((row) => (
            <tr key={row.criterion}>
              <th
                scope="row"
                className="bg-[#faf9f6] px-4 py-4 align-top font-semibold text-[#141920]"
              >
                {row.criterion}
              </th>
              <td className="px-4 py-4 align-top">{row.hand}</td>
              <td className="px-4 py-4 align-top">{row.pyrometer}</td>
              <td className="px-4 py-4 align-top">{row.tpms}</td>
              <td className="bg-[#fff9f5] px-4 py-4 align-top font-semibold text-[#141920]">
                {row.continuous}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
