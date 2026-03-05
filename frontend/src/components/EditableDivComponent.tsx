import React, {
  useEffect,
  useRef,
  useImperativeHandle,
  forwardRef,
  useState,
} from 'react';
import "./EditableDivComponent.css";

interface EditableDivProps {
  initialContent: string;
  onEdit: (updatedContent: string) => void;
  showDiff: boolean,
  className?: string;
  generateVis: (aboveText: string, tableHtml: string, belowText: string) => void;
}

export interface EditableDivHandle {
  getContent: () => string;
  updateContent: (newContent: string) => void;
}

type HoverData =
  | {
      kind: 'col';
      table: HTMLTableElement;
      columnIndex: number;
      tableRect: DOMRect;
      boundaryX: number;
    }
  | {
      kind: 'row';
      table: HTMLTableElement;
      rowIndex: number;
      tableRect: DOMRect;
      boundaryY: number;
    };

type PendingRegion =
  | {
      type: 'merge';
      a: { rowIndex: number; colIndex: number; cell: HTMLTableCellElement };
      b: { rowIndex: number; colIndex: number; cell: HTMLTableCellElement };
    }
  | {
      type: 'unmerge';
      cell: HTMLTableCellElement;
      rowIndex: number;
      colIndex: number;
    };

const EditableDiv = forwardRef<EditableDivHandle, EditableDivProps>(
  ({ initialContent, onEdit, showDiff, generateVis, ...rest }, ref) => {
    const overlayHostRef = useRef<HTMLDivElement>(null);
    const divRef = useRef<HTMLDivElement>(null);

    const [hoverData, setHoverData] = useState<HoverData | null>(null);
    const hoverTimeoutRef = useRef<number | null>(null);

    // Merge/unmerge states
    const [showMergeButton, setShowMergeButton] = useState<{
      table: HTMLTableElement;
      tableRect: DOMRect;
      left: number;
      top: number;
    } | null>(null);
    const [mergeMode, setMergeMode] = useState(false);
    const [mergeTable, setMergeTable] = useState<HTMLTableElement | null>(null);
    const [cornerA, setCornerA] = useState<{ rowIndex: number; colIndex: number; cell: HTMLTableCellElement } | null>(null);
    const [pendingRegion, setPendingRegion] = useState<PendingRegion | null>(null);

    // Initialize once
    useEffect(() => {
      if (divRef.current && !divRef.current.hasAttribute('data-initialized')) {
        divRef.current.innerHTML = initialContent;
        divRef.current.setAttribute('data-initialized', 'true');
      }
    }, [initialContent]);

    // Clean up timeout on unmount
    useEffect(() => {
      return () => {
        if (hoverTimeoutRef.current !== null) {
          clearTimeout(hoverTimeoutRef.current);
        }
      };
    }, []);

    const scheduleClearHover = () => {
      if (hoverTimeoutRef.current !== null) return;
      hoverTimeoutRef.current = window.setTimeout(() => {
        setHoverData(null);
        hoverTimeoutRef.current = null;
      }, 1000);
    };

    const clearScheduledHover = () => {
      if (hoverTimeoutRef.current !== null) {
        clearTimeout(hoverTimeoutRef.current);
        hoverTimeoutRef.current = null;
      }
    };

    const handleInput = (e: React.FormEvent<HTMLDivElement>) => {
      onEdit(e.currentTarget.innerHTML);
    };

    useImperativeHandle(ref, () => ({
      getContent: () => divRef.current?.innerHTML || '',
      updateContent: (newContent: string) => {
        if (!divRef.current) return;
        if (divRef.current) divRef.current.innerHTML = newContent;

      },
    }), [showDiff]);  // ← re-run whenever the toggle flips

    // Helpers
    const computeCellLogicalIndex = (cell: HTMLTableCellElement): number => {
      const tr = cell.parentElement as HTMLTableRowElement;
      let idx = 0;
      for (const c of Array.from(tr.cells)) {
        if (c === cell) break;
        idx += c.colSpan || 1;
      }
      return idx;
    };

    const clearMergeSelectionHighlights = (table: HTMLTableElement) => {
      Array.from(table.querySelectorAll('td,th')).forEach(cell => {
        cell.classList.remove('merge-selected');
      });
    };

    const highlightRegion = (
      table: HTMLTableElement,
      r1: number,
      c1: number,
      r2: number,
      c2: number
    ) => {
      clearMergeSelectionHighlights(table);
      const minR = Math.min(r1, r2);
      const maxR = Math.max(r1, r2);
      const minC = Math.min(c1, c2);
      const maxC = Math.max(c1, c2);

      for (let ri = minR; ri <= maxR; ri++) {
        const row = table.rows[ri];
        let logical = 0;
        for (const cell of Array.from(row.cells)) {
          const span = cell.colSpan || 1;
          const cellStart = logical;
          const cellEnd = logical + span - 1;
          // if intersects the region
          if (!(cellEnd < minC || cellStart > maxC)) {
            cell.classList.add('merge-selected');
          }
          logical += span;
        }
      }
    };

    const performMerge = (
      table: HTMLTableElement,
      a: { rowIndex: number; colIndex: number },
      b: { rowIndex: number; colIndex: number }
    ) => {
      const minR = Math.min(a.rowIndex, b.rowIndex);
      const maxR = Math.max(a.rowIndex, b.rowIndex);
      const minC = Math.min(a.colIndex, b.colIndex);
      const maxC = Math.max(a.colIndex, b.colIndex);

      // Single cell: unmerge if applicable
      if (minR === maxR && minC === maxC) {
        const row = table.rows[minR];
        // find the cell at logical index minC
        let logical = 0;
        let targetCell: HTMLTableCellElement | null = null;
        for (const cell of Array.from(row.cells)) {
          const span = cell.colSpan || 1;
          if (logical === minC) {
            targetCell = cell;
            break;
          }
          logical += span;
        }
        if (targetCell && ((targetCell.rowSpan || 1) > 1 || (targetCell.colSpan || 1) > 1)) {
          // Unmerge logic: reset targetCell spans to 1, insert new cells
          const origRowSpan = targetCell.rowSpan || 1;
          const origColSpan = targetCell.colSpan || 1;
          targetCell.rowSpan = 1;
          targetCell.colSpan = 1;
          for (let ri = minR; ri < minR + origRowSpan; ri++) {
            const rowIter = table.rows[ri];
            let logical2 = 0;
            let insertPos = -1;
            for (let ci = 0; ci < rowIter.cells.length; ci++) {
              const c = rowIter.cells[ci];
              const span = c.colSpan || 1;
              if (ri === minR) {
                if (logical2 === minC) {
                  insertPos = ci + 1;
                  break;
                }
              } else {
                if (logical2 >= minC) {
                  insertPos = ci;
                  break;
                }
              }
              logical2 += span;
            }
            if (ri !== minR) {
              for (let k = 0; k < origColSpan; k++) {
                const newCell = (insertPos >= 0 && insertPos < rowIter.cells.length)
                  ? rowIter.insertCell(insertPos)
                  : rowIter.insertCell(-1);
                newCell.innerHTML = "";
              }
            } else {
              if (origColSpan > 1 && insertPos !== -1) {
                for (let k = 1; k < origColSpan; k++) {
                  const newCell = rowIter.insertCell(insertPos);
                  newCell.innerHTML = "";
                }
              }
            }
          }
          onEdit(divRef.current?.innerHTML || '');
        }
        return;
      }

      // Merge region >1 cell
      // Find top-left cell at (minR, minC)
      let topLeftCell: HTMLTableCellElement | null = null;
      {
        const row0 = table.rows[minR];
        let logical = 0;
        for (const cell of Array.from(row0.cells)) {
          const span = cell.colSpan || 1;
          if (logical === minC) {
            topLeftCell = cell;
            break;
          }
          logical += span;
        }
      }
      if (!topLeftCell) return;
      const rowSpan = maxR - minR + 1;
      const colSpan = maxC - minC + 1;

      // Assume clean rectangle (no overlapping spans to split). Remove interior cells:
      for (let ri = minR; ri <= maxR; ri++) {
        const row = table.rows[ri];
        let logical = 0;
        for (let ci = 0; ci < row.cells.length; ) {
          const cell = row.cells[ci];
          const span = cell.colSpan || 1;
          const cellStart = logical;
          const cellEnd = logical + span - 1;
          if (ri === minR && logical === minC) {
            // top-left: skip
            logical += span;
            ci++;
            continue;
          }
          if (!(cellEnd < minC || cellStart > maxC)) {
            row.deleteCell(ci);
            // do not increment ci
            logical += span;
          } else {
            logical += span;
            ci++;
          }
        }
      }
      topLeftCell.rowSpan = rowSpan;
      topLeftCell.colSpan = colSpan;
      onEdit(divRef.current?.innerHTML || '');
    };

    // Handle cell clicks in merge mode
    const handleCellClickInMerge = (e: MouseEvent) => {
      if (!mergeMode || !mergeTable) return;
      const target = e.target as HTMLElement;
      const cell = target.closest('td,th') as HTMLTableCellElement | null;
      if (!cell || !mergeTable.contains(cell)) return;
      e.preventDefault();

      // Compute logical position
      const tr = cell.parentElement as HTMLTableRowElement;
      const rowIndex = Array.from(mergeTable.rows).indexOf(tr);
      const colIndex = computeCellLogicalIndex(cell);

      // If no cornerA yet:
      if (!cornerA) {
        // Check for unmerge possibility:
        if ((cell.rowSpan || 1) > 1 || (cell.colSpan || 1) > 1) {
          // highlight this single cell
          clearMergeSelectionHighlights(mergeTable);
          cell.classList.add('merge-selected');
          setPendingRegion({ type: 'unmerge', cell, rowIndex, colIndex });
        } else {
          // start merge corner A
          clearMergeSelectionHighlights(mergeTable);
          cell.classList.add('merge-selected');
          setCornerA({ rowIndex, colIndex, cell });
          setPendingRegion(null);
        }
      } else {
        // cornerA exists: interpret as second corner for merge
        const a = cornerA;
        // highlight full region between a and this cell
        highlightRegion(mergeTable, a.rowIndex, a.colIndex, rowIndex, colIndex);
        setPendingRegion({
          type: 'merge',
          a: { rowIndex: a.rowIndex, colIndex: a.colIndex, cell: a.cell },
          b: { rowIndex, colIndex, cell }
        });
      }
    };

    // Set up / tear down listener
    useEffect(() => {
      if (mergeMode && mergeTable) {
        mergeTable.addEventListener('click', handleCellClickInMerge);
      }
      return () => {
        if (mergeTable) {
          mergeTable.removeEventListener('click', handleCellClickInMerge);
        }
      };
    }, [mergeMode, mergeTable, cornerA]);

    // On mouse up, detect selection inside a table cell to show Merge button
    const handleMouseUp = () => {
      if (!divRef.current || !overlayHostRef.current) return;
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const anchor = sel.anchorNode;
        if (anchor) {
          const el = anchor.nodeType === Node.ELEMENT_NODE
            ? (anchor as Element)
            : anchor.parentElement;
          if (el) {
            const cell = el.closest('td,th') as HTMLTableCellElement | null;
            if (cell && divRef.current.contains(cell)) {
              const table = cell.closest('table') as HTMLTableElement | null;
              if (table) {
                const wrapperRect = overlayHostRef.current.getBoundingClientRect();
                const tableRect = table.getBoundingClientRect();
                const left = tableRect.left - wrapperRect.left + 5;
                const top = tableRect.top - wrapperRect.top - 30;
                setShowMergeButton({ table, tableRect, left, top });
                return;
              }
            }
          }
        }
      }
      // else clear, unless in mergeMode
      if (!mergeMode) {
        setShowMergeButton(null);
      }
    };

    // Click handler for Merge button
    const handleMergeButtonClick = () => {
      if (mergeMode) {
        // cancel entire merge mode
        if (mergeTable) clearMergeSelectionHighlights(mergeTable);
        setMergeMode(false);
        setMergeTable(null);
        setCornerA(null);
        setPendingRegion(null);
        setShowMergeButton(null);
      } else if (showMergeButton) {
        setMergeMode(true);
        setMergeTable(showMergeButton.table);
        setCornerA(null);
        setPendingRegion(null);
      }
    };

    // Confirm / Cancel handlers for pendingRegion
    const handleConfirm = () => {
      if (!pendingRegion || !mergeTable) return;
      if (pendingRegion.type === 'unmerge') {
        performMerge(mergeTable, { rowIndex: pendingRegion.rowIndex, colIndex: pendingRegion.colIndex }, { rowIndex: pendingRegion.rowIndex, colIndex: pendingRegion.colIndex });
      } else if (pendingRegion.type === 'merge') {
        performMerge(mergeTable,
          { rowIndex: pendingRegion.a.rowIndex, colIndex: pendingRegion.a.colIndex },
          { rowIndex: pendingRegion.b.rowIndex, colIndex: pendingRegion.b.colIndex }
        );
      }
      // cleanup after a brief delay so highlight is visible:
      setTimeout(() => {
        if (mergeTable) clearMergeSelectionHighlights(mergeTable);
        setMergeMode(false);
        setMergeTable(null);
        setCornerA(null);
        setPendingRegion(null);
        setShowMergeButton(null);
      }, 50);
    };

    const handleCancel = () => {
      if (mergeTable) clearMergeSelectionHighlights(mergeTable);
      setCornerA(null);
      setPendingRegion(null);
      // remain in mergeMode so the user could re-click cells, or we could exit mergeMode entirely:
      // here we keep mergeMode=true so user can start selecting again, but if you prefer abort entirely:
      // setMergeMode(false); setMergeTable(null); setShowMergeButton(null);
    };

    // Positioning for confirm UI: compute relative to wrapper
    const renderConfirmUI = () => {
      if (!pendingRegion || !overlayHostRef.current) return null;
      const wrapperRect = overlayHostRef.current.getBoundingClientRect();
      let regionRect: DOMRect;
      if (pendingRegion.type === 'unmerge') {
        regionRect = pendingRegion.cell.getBoundingClientRect();
      } else {
        const rectA = pendingRegion.a.cell.getBoundingClientRect();
        const rectB = pendingRegion.b.cell.getBoundingClientRect();
        const left = Math.min(rectA.left, rectB.left);
        const top = Math.min(rectA.top, rectB.top);
        const right = Math.max(rectA.right, rectB.right);
        const bottom = Math.max(rectA.bottom, rectB.bottom);
        // create a DOMRect-like object:
        regionRect = new DOMRect(left, top, right - left, bottom - top);
      }
      // position confirm UI above the regionRect, centered horizontally
      const left = regionRect.left - wrapperRect.left + regionRect.width / 2 - 60; // adjust half of button container width (~120px)
      const top = regionRect.top - wrapperRect.top - 40; // 40px above
      const isUnmerge = pendingRegion.type === 'unmerge';
      const confirmLabel = isUnmerge ? 'Unmerge' : 'Merge';
      return (
        <div
          style={{
            position: 'absolute',
            left: left,
            top: top,
            zIndex: 3000,
            backgroundColor: 'white',
            borderRadius: '4px',
            boxShadow: '0 1px 4px rgba(0,0,0,0.3)',
            padding: '4px',
            display: 'flex',
            gap: '8px',
          }}
          onMouseDown={e => e.preventDefault()}
        >
          <button onClick={handleConfirm} style={{ cursor: 'pointer' }}>
            {confirmLabel}
          </button>
          <button onClick={handleCancel} style={{ cursor: 'pointer' }}>
            Cancel
          </button>
        </div>
      );
    };

    // Existing add/delete handlers and helpers (unchanged)...

    const handleAddClick = () => {
      if (!hoverData) return;
      if (hoverData.kind === 'col') {
        addColumnAt(hoverData.table, hoverData.columnIndex);
      } else {
        const { table, rowIndex } = hoverData;
        const refRow =
          rowIndex < table.rows.length
            ? table.rows[rowIndex]
            : table.rows[table.rows.length - 1];
        addRowAt(table, rowIndex, refRow);
      }
      setHoverData(null);
      clearScheduledHover();
    };

    const handleDeleteClick = () => {
      if (!hoverData) return;
      if (hoverData.kind === 'col') {
        deleteColumnAt(hoverData.table, hoverData.columnIndex);
      } else {
        deleteRowAt(hoverData.table, hoverData.rowIndex);
      }
      setHoverData(null);
      clearScheduledHover();
    };

    const addColumnAt = (table: HTMLTableElement, columnIndex: number) => {
      Array.from(table.rows).forEach((row) => {
        let acc = 0;
        let inserted = false;
        for (let ci = 0; ci < row.cells.length; ci++) {
          const cell = row.cells[ci];
          const span = cell.colSpan || 1;
          if (columnIndex === acc) {
            const newCell = row.insertCell(ci);
            newCell.innerHTML = "";
            inserted = true;
            break;
          }
          if (columnIndex > acc && columnIndex < acc + span) {
            cell.colSpan = span - 1;
            const newCell = row.insertCell(ci + 1);
            newCell.innerHTML = "";
            inserted = true;
            break;
          }
          acc += span;
        }
        if (!inserted) {
          const newCell = row.insertCell(-1);
          newCell.innerHTML = "";
        }
      });
      if (divRef.current) onEdit(divRef.current.innerHTML);
    };

    const deleteColumnAt = (table: HTMLTableElement, columnIndex: number) => {
      const rowCount = table.rows.length;
      for (let r = 0; r < rowCount; r++) {
        const row = table.rows[r];
        let acc = 0;
        for (let ci = 0; ci < row.cells.length; ci++) {
          const cell = row.cells[ci];
          const span = cell.colSpan || 1;
          if (columnIndex >= acc && columnIndex < acc + span) {
            if (span > 1) {
              cell.colSpan = span - 1;
            } else {
              row.deleteCell(ci);
            }
            break;
          }
          acc += span;
        }
      }
      if (divRef.current) onEdit(divRef.current.innerHTML);
    };

    const addRowAt = (
      table: HTMLTableElement,
      rowIndex: number,
      referenceRow: HTMLTableRowElement
    ) => {
      const newRow = table.insertRow(rowIndex);
      for (const cell of Array.from(referenceRow.cells)) {
        const newCell = newRow.insertCell(-1);
        newCell.colSpan = cell.colSpan || 1;
        newCell.innerHTML = "";
      }
      if (divRef.current) onEdit(divRef.current.innerHTML);
    };

    const deleteRowAt = (table: HTMLTableElement, rowIndex: number) => {
      const rowCount = table.rows.length;
      if (rowIndex < 0 || rowIndex >= rowCount) return;
      if (rowCount === 1) {
        const onlyRow = table.rows[0];
        while (onlyRow.cells.length) {
          onlyRow.deleteCell(0);
        }
      } else {
        table.deleteRow(rowIndex);
      }
      if (divRef.current) onEdit(divRef.current.innerHTML);
    };

    const handleMouseMove = (e: React.MouseEvent) => {
      if (!divRef.current) {
        scheduleClearHover();
        return;
      }
      const target = e.target as Node;
      const cell = (target instanceof Element)
        ? target.closest('td,th') as HTMLTableCellElement | null
        : null;
      if (!cell || !divRef.current.contains(cell)) {
        scheduleClearHover();
        return;
      }
      const cellRect = cell.getBoundingClientRect();
      const table = cell.closest('table') as HTMLTableElement | null;
      if (!table) {
        scheduleClearHover();
        return;
      }
      const tableRect = table.getBoundingClientRect();
      const threshold = 10;
      const x = e.clientX, y = e.clientY;
      const nearTableTopOrBottom =
        Math.abs(y - tableRect.top) <= threshold ||
        Math.abs(y - tableRect.bottom) <= threshold;

      clearScheduledHover();

      // Column priority near the table's outer top/bottom edges (corner ambiguity)
      let side: 'left' | 'right' | null = null;
      if (Math.abs(x - cellRect.left) <= threshold) side = 'left';
      else if (Math.abs(x - cellRect.right) <= threshold) side = 'right';

      if (nearTableTopOrBottom && side) {
        const logicalIndex = computeCellLogicalIndex(cell);
        const columnIndex =
          side === 'left'
            ? logicalIndex
            : logicalIndex + (cell.colSpan || 1);
        const boundaryX = side === 'left' ? cellRect.left : cellRect.right;
        const prev = hoverData;
        if (
          !prev ||
          prev.kind !== 'col' ||
          prev.table !== table ||
          (prev.kind === 'col' && prev.columnIndex !== columnIndex)
        ) {
          setHoverData({
            kind: 'col',
            table,
            columnIndex,
            tableRect,
            boundaryX,
          });
        }
        return;
      }

      // Row-check
      if (Math.abs(y - cellRect.top) <= threshold) {
        const tr = cell.parentElement as HTMLTableRowElement;
        const rowIndex = Array.from(table.rows).indexOf(tr);
        const rowRect = tr.getBoundingClientRect();
        const boundaryY = rowRect.top;
        const prev = hoverData;
        if (
          !prev ||
          prev.kind !== 'row' ||
          prev.table !== table ||
          prev.rowIndex !== rowIndex
        ) {
          setHoverData({
            kind: 'row',
            table,
            rowIndex,
            tableRect,
            boundaryY,
          });
        }
        return;
      }
      if (Math.abs(y - cellRect.bottom) <= threshold) {
        const tr = cell.parentElement as HTMLTableRowElement;
        const rowIndex = Array.from(table.rows).indexOf(tr) + 1;
        const rowRect = tr.getBoundingClientRect();
        const boundaryY = rowRect.bottom;
        const prev = hoverData;
        if (
          !prev ||
          prev.kind !== 'row' ||
          prev.table !== table ||
          prev.rowIndex !== rowIndex
        ) {
          setHoverData({
            kind: 'row',
            table,
            rowIndex,
            tableRect,
            boundaryY,
          });
        }
        return;
      }

      // Column-check
      if (side) {
        const logicalIndex = computeCellLogicalIndex(cell);
        const columnIndex =
          side === 'left'
            ? logicalIndex
            : logicalIndex + (cell.colSpan || 1);
        const boundaryX = side === 'left' ? cellRect.left : cellRect.right;
        const prev = hoverData;
        if (
          !prev ||
          prev.kind !== 'col' ||
          prev.table !== table ||
          (prev.kind === 'col' && prev.columnIndex !== columnIndex)
        ) {
          setHoverData({
            kind: 'col',
            table,
            columnIndex,
            tableRect,
            boundaryX,
          });
        }
        return;
      }

      scheduleClearHover();
    };

    const handleMouseLeave = () => {
      scheduleClearHover();
    };

    const handleGenerateVisualization = () => {
      if (!divRef.current) return;

      // 1️⃣ Find the active table
      const sel = window.getSelection();
      if (!sel?.rangeCount) return;
      let node: Node | null = sel.anchorNode;
      if (!node) return;
      if (node.nodeType === Node.TEXT_NODE) {
        node = node.parentElement;
      }
      if (!node || node.nodeType !== Node.ELEMENT_NODE) return;
      const table = (node as HTMLElement).closest('table');
      if (!table) return;

      const tableHtml = table.outerHTML;

      // 2️⃣ Collector for above/below
      const collectAround = (
        start: Node | null,
        step: (n: Node) => Node | null,
        climb: (n: Node) => Node | null,
        reverseAtEnd = false
      ): string => {
        const segments: string[] = [];
        let chars = 0;
        let cur = start;
        let parent = start?.parentNode ?? null;

        while (cur && chars < 100) {
          // grab text from text nodes or certain elements
          let txt = '';
          if (cur.nodeType === Node.TEXT_NODE) {
            txt = cur.textContent?.trim() || '';
          } else if (cur.nodeType === Node.ELEMENT_NODE) {
            const el = cur as HTMLElement;
            // you can expand this list if you want other tags
            if (['BUTTON', 'P', 'SPAN', 'DIV'].includes(el.tagName)) {
              txt = el.textContent?.trim() || '';
            }
          }

          if (txt) {
            segments.push(txt);
            chars += txt.length;
          }

          // advance in this level
          const nextSibling = step(cur);
          if (nextSibling) {
            cur = nextSibling;
          } else if (parent) {
            // climb up and then step from the parent
            const up = climb(parent);
            if (up) {
              parent = up.parentNode;
              cur = step(up);
            } else {
              break;
            }
          } else {
            break;
          }
        }

        const out = reverseAtEnd ? segments.reverse().join(' ') : segments.join(' ');
        return out;
      };

      // 3️⃣ Above: start from the node just before the table
      const aboveText = collectAround(
        table.previousSibling?table.previousSibling:table.parentNode,
        n => n.previousSibling,
        n => n.parentNode,
        true // reverse so it reads top-down
      );

      // 4️⃣ Below: start from the node just after the table
      const belowText = collectAround(
        table.nextSibling?table.nextSibling:table.parentNode,
        n => n.nextSibling,
        n => n.parentNode,
        false
      );

      generateVis(aboveText, tableHtml, belowText)

    };


    const renderHoverIndicator = () => {
      if (!hoverData || !overlayHostRef.current) return null;
      const wrapperRect = overlayHostRef.current.getBoundingClientRect();
      const indicatorThickness = 4;
      const iconSize = 20;
      const handleGap = 8;
      const snap = (value: number) => Math.round(value);
      const clamp = (value: number, min: number, max: number) =>
        Math.max(min, Math.min(max, value));
      const hostWidth = wrapperRect.width;
      const hostHeight = wrapperRect.height;
      const baseHandleStyle: React.CSSProperties = {
        position: 'absolute',
        width: iconSize,
        height: iconSize,
        borderRadius: '50%',
        backgroundColor: 'white',
        border: '1px solid #888',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: '16px',
        lineHeight: 1,
        cursor: 'pointer',
        pointerEvents: 'auto',
        zIndex: 2000,
        boxShadow: '0 2px 8px rgba(0,0,0,0.35)',
      };

      if (hoverData.kind === 'col') {
        const tableRect = hoverData.table.getBoundingClientRect();
        const { boundaryX } = hoverData;
        const xInWrapper = snap(boundaryX - wrapperRect.left);
        const yTopInWrapper = snap(tableRect.top - wrapperRect.top);
        const lineLeft = clamp(
          snap(xInWrapper - indicatorThickness / 2),
          0,
          Math.max(0, hostWidth - indicatorThickness)
        );
        const xForHandle = clamp(snap(xInWrapper - iconSize / 2), 0, Math.max(0, hostWidth - iconSize));
        const lineTop = clamp(yTopInWrapper, 0, Math.max(0, hostHeight));
        const lineHeight = Math.max(0, snap(Math.min(tableRect.height, hostHeight - lineTop)));
        const barStyle: React.CSSProperties = {
          position: 'absolute',
          left: lineLeft,
          top: lineTop,
          width: indicatorThickness,
          height: lineHeight,
          backgroundColor: 'rgba(0,120,215,0.3)',
          pointerEvents: 'none',
          zIndex: 900,
        };
        const addIconStyle: React.CSSProperties = {
          ...baseHandleStyle,
          left: snap(xForHandle),
          top: clamp(snap(yTopInWrapper - iconSize - handleGap), 0, Math.max(0, hostHeight - iconSize)),
        };
        const deleteIconStyle: React.CSSProperties = {
          ...baseHandleStyle,
          left: snap(xForHandle),
          top: clamp(
            snap(yTopInWrapper + tableRect.height + handleGap),
            0,
            Math.max(0, hostHeight - iconSize)
          ),
        };
        return (
          <>
            <div style={barStyle} />
            <div
              style={addIconStyle}
              onClick={handleAddClick}
              onMouseDown={e => e.preventDefault()}
              title="Insert column"
            >
              +
            </div>
            <div
              style={deleteIconStyle}
              onClick={handleDeleteClick}
              onMouseDown={e => e.preventDefault()}
              title="Delete column"
            >
              -
            </div>
          </>
        );
      } else {
        const tableRect = hoverData.table.getBoundingClientRect();
        const { boundaryY } = hoverData;
        const yInWrapper = snap(boundaryY - wrapperRect.top);
        const xLeftInWrapper = snap(tableRect.left - wrapperRect.left);
        const lineTop = clamp(
          snap(yInWrapper - indicatorThickness / 2),
          0,
          Math.max(0, hostHeight - indicatorThickness)
        );
        const yForHandle = clamp(snap(yInWrapper - iconSize / 2), 0, Math.max(0, hostHeight - iconSize));
        const lineLeft = clamp(xLeftInWrapper, 0, Math.max(0, hostWidth));
        const lineWidth = Math.max(0, snap(Math.min(tableRect.width, hostWidth - lineLeft)));
        const barStyle: React.CSSProperties = {
          position: 'absolute',
          left: lineLeft,
          top: lineTop,
          width: lineWidth,
          height: indicatorThickness,
          backgroundColor: 'rgba(0,120,215,0.3)',
          pointerEvents: 'none',
          zIndex: 900,
        };
        const addIconStyle: React.CSSProperties = {
          ...baseHandleStyle,
          left: clamp(snap(xLeftInWrapper - iconSize - handleGap), 0, Math.max(0, hostWidth - iconSize)),
          top: snap(yForHandle),
        };
        const deleteIconStyle: React.CSSProperties = {
          ...baseHandleStyle,
          left: clamp(
            snap(xLeftInWrapper + tableRect.width + handleGap),
            0,
            Math.max(0, hostWidth - iconSize)
          ),
          top: snap(yForHandle),
        };
        return (
          <>
            <div style={barStyle} />
            <div
              style={addIconStyle}
              onClick={handleAddClick}
              onMouseDown={e => e.preventDefault()}
              title="Insert row"
            >
              +
            </div>
            <div
              style={deleteIconStyle}
              onClick={handleDeleteClick}
              onMouseDown={e => e.preventDefault()}
              title="Delete row"
            >
              -
            </div>
          </>
        );
      }
    };

    return (
      <div
        ref={overlayHostRef}
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
        onMouseUp={handleMouseUp}
        {...rest}
        style={{ ...(rest as any).style, position: 'relative' }}
      >
        <div
          ref={divRef}
          contentEditable
          onInput={handleInput}
          className="htmlDataContent"
          style={{
            display: 'block',
            width: '100%',
            minHeight: '100px',
          }}
        />
        {renderHoverIndicator()}
        {showMergeButton && (
          <div className='tableButtons' style={{display: 'flex', position: 'absolute', left: showMergeButton.left, top: showMergeButton.top - 1, zIndex: 700, padding: '4px 8px', background: 'rgba(255, 255, 255, 0.6)', boxShadow: '0 1px 4px rgba(0,0,0,0.3)', borderRadius: '10px'}}>
          <button
            style={{
              fontSize: '14px',
              cursor: 'pointer',
            }}
            onMouseDown={e => e.preventDefault()}
            onClick={handleMergeButtonClick}
          >
            {mergeMode ? 'Done' : 'Merge/Unmerge cells'}
          </button>
          {false && !mergeMode &&<button
            style={{
              marginLeft: '4px',
              fontSize: '14px',
              cursor: 'pointer',
            }}
            onMouseDown={e => e.preventDefault()}
            onClick={handleGenerateVisualization}
          >
            Show Visualization
          </button>
           }
          </div>
        )}
        {renderConfirmUI()}
      </div>
    );
  }
);

export default EditableDiv;
