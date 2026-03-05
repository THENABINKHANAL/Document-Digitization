import React, { useMemo, useState, useEffect } from 'react';
import { Typography, Collapse, Button, Switch } from 'antd';
import { diffHtmlTree } from './diffHelpers';
import { SectionHistory } from '../api/sections.ts';
import {IMAGE_BASE_URL} from '../config.ts'
const { Text } = Typography;
const { Panel } = Collapse;
const { Group: ButtonGroup } = Button;

type ViewMode = 'initial' | 'user' | 'final';
type DiffMode = 'initialToUser' | 'initialToFinal';

interface HistoryContentProps {
  sectionID: string;
  selectedItem: SectionHistory | null;
}

const HistoryContent: React.FC<HistoryContentProps> = ({
  sectionID,
  selectedItem,
}) => {
  // ---------------------------------------------------
  // LOCAL STATE (moved inside)
  // ---------------------------------------------------
  const [viewMode, setViewMode] = useState<ViewMode>('final');
  const [diffMode, setDiffMode] = useState<DiffMode>('initialToFinal');
  const [showDiff, setShowDiff] = useState<boolean>(false);

  // whenever we switch to a brand‑new selectedItem, reset to defaults
  useEffect(() => {
    setViewMode('final');
    setDiffMode('initialToFinal');
    setShowDiff(false);
  }, [selectedItem]);

  // ---------------------------------------------------
  // COMPUTED HTML
  // ---------------------------------------------------
  const contentHtml = useMemo(() => {
    if (!selectedItem) return '';
    if (showDiff) {
      const oldContent = selectedItem.previous_state?.content || '';
      const newContent =
        diffMode === 'initialToUser'
          ? selectedItem.user_update?.content || ''
          : selectedItem.section_data.content;
      return diffHtmlTree(oldContent, newContent);
    }
    switch (viewMode) {
      case 'initial':
        return selectedItem.previous_state?.content || '<p><em>No initial version</em></p>';
      case 'user':
        return selectedItem.user_update?.content || '<p><em>No user edit</em></p>';
      case 'final':
      default:
        return selectedItem.section_data.content;
    }
  }, [selectedItem, viewMode, showDiff, diffMode]);

  return (
    <div style={{ flex: 1, overflow: 'auto', padding: 16 }}>
      {selectedItem?.user_update?.section_data_instruction && (
        <Text style={{ marginBottom: 12, display: 'block' }}>
          <b>User Instruction for editing:</b> {selectedItem.user_update.section_data_instruction}
        </Text>
      )}

      <Collapse style={{ marginBottom: 12 }}>
        <Panel header="Show Image" key="1">
          <img
            src={`${IMAGE_BASE_URL}/media/sections/${sectionID}.png`}
            alt="Section Data"
            style={{ maxWidth: '100%' }}
          />
        </Panel>
      </Collapse>

      <div style={{ display: 'flex', justifyContent: 'space-between', overflow: 'auto' }}>
        <ButtonGroup style={{ marginBottom: 12 }}>
          {showDiff ? (
            <>
              <Button
                type={diffMode === 'initialToUser' ? 'primary' : 'default'}
                disabled={!selectedItem?.previous_state || !selectedItem?.user_update}
                onClick={() => setDiffMode('initialToUser')}
              >
                Initial → User Edit
              </Button>
              <Button
                type={diffMode === 'initialToFinal' ? 'primary' : 'default'}
                disabled={!selectedItem?.previous_state}
                onClick={() => setDiffMode('initialToFinal')}
              >
                Initial → Final
              </Button>
            </>
          ) : (
            <>
              <Button
                type={viewMode === 'initial' ? 'primary' : 'default'}
                disabled={!selectedItem?.previous_state}
                onClick={() => setViewMode('initial')}
              >
                Initial
              </Button>
              <Button
                type={viewMode === 'user' ? 'primary' : 'default'}
                disabled={!selectedItem?.user_update}
                onClick={() => setViewMode('user')}
              >
                User Edit
              </Button>
              <Button
                type={viewMode === 'final' ? 'primary' : 'default'}
                onClick={() => setViewMode('final')}
              >
                Final
              </Button>
            </>
          )}
        </ButtonGroup>

        {(selectedItem?.previous_state || selectedItem?.user_update) && (
          <Switch
            checked={showDiff}
            onChange={setShowDiff}
            checkedChildren="Hide diff"
            unCheckedChildren="Show diff"
          />
        )}
      </div>

      <div style={{ flex: 1, overflowY: 'auto', whiteSpace: 'pre-wrap' }}>
        <div dangerouslySetInnerHTML={{ __html: contentHtml }} />
      </div>
    </div>
  );
};

export default HistoryContent;
