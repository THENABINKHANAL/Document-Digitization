import React, { useState, useRef, useEffect } from 'react';
import { Button, Dropdown, Menu, Input, message, Select, Spin } from 'antd';
import { LoadingOutlined, CheckOutlined, CloseOutlined, CheckCircleTwoTone } from '@ant-design/icons';
import EditableDiv from './EditableDivComponent';
import { EditableDivHandle } from "./EditableDivComponent"
import { useSectionUpdate } from '../hooks/useSection';
import { useStore } from '../context/StoreContext';
import { EyeOutlined, EyeInvisibleOutlined, HistoryOutlined } from '@ant-design/icons';
import { Tooltip } from 'antd';
import { diffWords } from 'diff';
import HistoryModal from './HistoryModal';
import {
  SectionHistory,
  submitReview,
  fetchReviewIssues,
  fetchDocumentSimilarity,
  DocumentSimilarityResponse,
} from '../api/sections';
import DocumentSimilarityModal from './DocumentSimilarityModal';

import "./HTMLDataViewerElem.css";
import VisualizationModal from './VisualizationModal';

const { TextArea } = Input;

const bboxTypeMapping: Record<number, string> = {
  0: 'text',
  1: 'title',
  2: 'text',
  3: 'table',
  4: 'figure',
};

const getNormalizedSectionType = (type?: number) => bboxTypeMapping[type ?? -1] || 'section';

interface SaveState {
  loading: boolean;
  dropdownVisible: boolean;
}

interface HTMLDataViewerElemProps {
  htmlData: {
    id: string;
    type: string;
    data: string;
    section_data_id?: string;
    sectionDataId?: string;
    // add other properties as needed
  };
  isActive: boolean;
  resetCounter?: number;
  activeEditingDataId: string | null;
  dispatch: React.Dispatch<any>;
  viewedDataType: string;
  onCancel?: (id: string) => void;
  onEdit?: (id: string, updatedContent: string) => void;
  registerRef: (id: string, el: HTMLDivElement | null) => void;

  onEditts?: (id: string) => void;
  feedbackVisibleState?: string;
}

const HTMLDataViewerElem: React.FC<HTMLDataViewerElemProps> = ({
  htmlData,
  isActive,
  resetCounter,
  activeEditingDataId,
  dispatch,
  viewedDataType,
  registerRef,
  feedbackVisibleState: feedbackVisibleStateProp,
}) => {
  const { state } = useStore();
  const { previousSaves } = state;

  const { handleUpdate } = useSectionUpdate();
  const [saveState, setSaveState] = useState<SaveState>({ loading: false, dropdownVisible: false });
  const editableRef = useRef<EditableDivHandle>(null);

  const [edited, setEdited] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [showDiff, setShowDiff] = useState<boolean>(false);
  const [historyVisible, setHistoryVisible] = useState(false);
  const [visualizationVisible, setVisualizationVisible] = useState(false);
  const [visLoadData, setVisLoadData] = useState({});
  const [similarityVisible, setSimilarityVisible] = useState(false);
  const [similarityLoading, setSimilarityLoading] = useState(false);
  const [similarityData, setSimilarityData] = useState<DocumentSimilarityResponse | null>(null);
  const [selectedSimilaritySectionIds, setSelectedSimilaritySectionIds] = useState<string[]>([]);
  const [similarityPreviewMode, setSimilarityPreviewMode] = useState<'document' | 'type'>('document');
  const [similarityThreshold, setSimilarityThreshold] = useState(0.78);
  const DEFAULT_PAGE_SELECTION_THRESHOLD = 0.78;

  const [instructions, setInstructions] = useState<string>('');

  const [feedbackVisibleState, setFeedbackVisibleState] = useState<string>(feedbackVisibleStateProp ?? '');
  const [feedbackErrorType, setFeedbackErrorType] = useState<string>('');
  const [feedbackCustomIssue, setFeedbackCustomIssue] = useState<string>('');
  const [feedbackScore, setFeedbackScore] = useState<number | null>(null);
  const [feedbackText, setFeedbackText] = useState<string>('');
  const [feedbackIssueOptions, setFeedbackIssueOptions] = useState<string[]>([]);
  const [feedbackIssueOptionsLoading, setFeedbackIssueOptionsLoading] = useState<boolean>(false);
  const [submittedReviewCounts, setSubmittedReviewCounts] = useState<
    Array<{ updateType: number; totalReviews: number; isMultiSectionChange: number }>
  >([]);
  const OTHER_ISSUE_VALUE = '__other__';

  useEffect(() => {
    if (feedbackVisibleStateProp !== undefined) {
      setFeedbackVisibleState(feedbackVisibleStateProp);
    }
  }, [feedbackVisibleStateProp]);

  useEffect(() => {
    setInstructions('');
  }, [htmlData.id, resetCounter]);

  useEffect(() => {
    if (feedbackVisibleState === '') {
      return;
    }

    let isMounted = true;
    const loadIssues = async () => {
      setFeedbackIssueOptionsLoading(true);
      try {
        const issues = await fetchReviewIssues();
        if (!isMounted) return;
        setFeedbackIssueOptions(
          Array.from(new Set(issues.map((issue) => issue.trim()).filter(Boolean)))
        );
      } catch {
        if (isMounted) {
          setFeedbackIssueOptions([]);
          message.error('Failed to load issue types');
        }
      } finally {
        if (isMounted) {
          setFeedbackIssueOptionsLoading(false);
        }
      }
    };

    loadIssues();
    return () => {
      isMounted = false;
    };
  }, [feedbackVisibleState]);

  const handleSave = () => {
    setSaveState({ loading: true, dropdownVisible: true });
  };

  const getSimilaritySelectionForThreshold = (
    result: DocumentSimilarityResponse,
    threshold: number
  ) =>
    result.matches
      .filter(
        (match) =>
          match.section_id !== htmlData.id &&
          typeof match.combined_score === 'number' &&
          match.combined_score > threshold
      )
      .map((match) => match.section_id);

  const openDocumentSimilarityPreview = async () => {
    setSaveState({ loading: false, dropdownVisible: false });
    setSimilarityPreviewMode('document');
    setSimilarityThreshold(DEFAULT_PAGE_SELECTION_THRESHOLD);
    setSelectedSimilaritySectionIds([]);
    setSimilarityVisible(true);
    setSimilarityLoading(true);

    try {
      const result = await fetchDocumentSimilarity(htmlData.id);
      setSimilarityData(result);
      setSelectedSimilaritySectionIds(
        getSimilaritySelectionForThreshold(result, DEFAULT_PAGE_SELECTION_THRESHOLD)
      );
    } catch (error: any) {
      setSimilarityVisible(false);
      message.error(error?.message || 'Failed to load document similarity preview');
    } finally {
      setSimilarityLoading(false);
    }
  };

  const openTypePreview = () => {
    setSaveState({ loading: false, dropdownVisible: false });
    setSimilarityPreviewMode('type');
    setSimilarityLoading(false);

    const currentViewerSectionType = (((state as any).images || []) as Array<any>)
      .flatMap((image) => (image.sections || []) as Array<any>)
      .find((section) => section.id === htmlData.id)?.type;
    const normalizedSourceType = getNormalizedSectionType(currentViewerSectionType);

    const sameTypeSectionIds = (((state as any).images || []) as Array<any>)
      .flatMap((image) => (image.sections || []) as Array<any>)
      .filter(
        (section) =>
          section.id !== htmlData.id &&
          currentViewerSectionType !== undefined &&
          getNormalizedSectionType(section.type) === normalizedSourceType
      )
      .map((section) => section.id);

    setSimilarityData({
      source_section_id: htmlData.id,
      document_id: '',
      source_embedding_count: 0,
      source_image_embedding_count: 0,
      score_weights: {
        text: 0,
        image: 0,
      },
      matches: [],
    });
    setSelectedSimilaritySectionIds(sameTypeSectionIds);
    setSimilarityVisible(true);
  };

  const evaluateDiff = (prvContent: any, newContent: any) => {
    const d = diffWords(prvContent, newContent);
    const highlighted = d.map(part => {
      if (part.added) return `<span class="diff-added">${part.value}</span>`;
      if (part.removed) return `<span class="diff-removed">${part.value}</span>`;
      return part.value;
    }).join('');
    return highlighted;
  };

  useEffect(() => {
    if (editableRef.current) {
      if ((previousSaves as any)[htmlData.id] !== undefined) {
        setShowDiff(true);
        editableRef.current.updateContent(
          evaluateDiff((previousSaves as any)[htmlData.id], htmlData.data)
        );
        setTimeout(() => {
          setShowDiff(false);
          editableRef.current?.updateContent(htmlData.data);
        }, 2000);
      } else {
        editableRef.current.updateContent(htmlData.data);
      }
    }
  }, [htmlData.data]);

  const toggleDiff = () => {
    if (!showDiff) {
      editableRef.current?.updateContent(
        evaluateDiff((previousSaves as any)[htmlData.id], htmlData.data)
      );
    } else {
      editableRef.current?.updateContent(htmlData.data);
    }
    setShowDiff(!showDiff);
  };

  const onEditLocal = () => {
    setEdited(true);
  };

  const openHistory = () => {
    setHistoryVisible(true);
  };

  const closeHistory = () => {
    setHistoryVisible(false);
  };

  const openVisualization = () => {
    setVisualizationVisible(true);
  };

  const closeVisualization = () => {
    setVisualizationVisible(false);
  };

  const onCancelLocal = () => {
    editableRef.current?.updateContent(htmlData.data);
    setEdited(false);
    setInstructions('');
  };

  const handleSaveOptionSelect = async (
    option: string,
    updateUsingHistory: boolean = false,
    extraPayload: Record<string, unknown> = {}
  ) => {
    setSaveState({ loading: true, dropdownVisible: false });
    const content = editableRef.current?.getContent() ?? '';
    (previousSaves as any)[htmlData.id] = content;

    await handleUpdate(
      {
        data_type: viewedDataType,
        content,
        section_data_instruction: instructions,
        updateType: option,
        ...extraPayload,
      },
      htmlData.id,
      updateUsingHistory
    );

    setSaveState({ loading: false, dropdownVisible: false });
    setEdited(false);
    setInstructions('');

    //if (
    //  !skipFeedback &&
    //  !updateUsingHistory &&
    //  !headerTitle.startsWith("User Study ")
    //) {
    //  setFeedbackVisibleState('input');
    //}

    //if(option==="type"||option==="document"){
    //  debugger
    //  window.dispatchEvent(new Event('reloadDocument'));
    //}
  };

  const closeSimilarityModal = () => {
    if (similarityLoading) {
      return;
    }
    setSimilarityVisible(false);
    setSimilarityData(null);
    setSelectedSimilaritySectionIds([]);
    setSimilarityPreviewMode('document');
    setSimilarityThreshold(DEFAULT_PAGE_SELECTION_THRESHOLD);
  };

  const confirmDocumentWideSave = async () => {
    setSimilarityVisible(false);
    setSimilarityData(null);
    await handleSaveOptionSelect('selected', false, {
      selectedSectionIDs: selectedSimilaritySectionIds,
    });
    setSelectedSimilaritySectionIds([]);
  };

  const toggleSimilaritySectionSelection = (sectionId: string, checked: boolean) => {
    if (sectionId === htmlData.id) {
      return;
    }

    setSelectedSimilaritySectionIds((prev) => {
      const nextSet = new Set(prev);
      if (checked) {
        nextSet.add(sectionId);
      } else {
        nextSet.delete(sectionId);
      }
      return Array.from(nextSet);
    });
  };

  const toggleSimilarityPageSelection = (sectionIds: string[], checked: boolean) => {
    setSelectedSimilaritySectionIds((prev) => {
      const nextSet = new Set(prev);
      sectionIds.forEach((sectionId) => {
        if (checked) {
          nextSet.add(sectionId);
        } else {
          nextSet.delete(sectionId);
        }
      });
      return Array.from(nextSet);
    });
  };

  const updateSimilarityThresholdSelection = (threshold: number) => {
    setSimilarityThreshold(threshold);
    if (!similarityData || similarityPreviewMode !== 'document') {
      return;
    }

    setSelectedSimilaritySectionIds(
      getSimilaritySelectionForThreshold(similarityData, threshold)
    );
  };

  const generateVis = async (aboveText: string, tableHtml: string, belowText: string) => {
    setVisLoadData({
      aboveText, tableHtml, belowText
    });
    openVisualization();
  };

  const handleUseHistory = (item: SectionHistory) => {
    editableRef.current?.updateContent(item.section_data.content);
    setEdited(true);
    setHistoryVisible(false);
    setInstructions('');
    void handleSaveOptionSelect("section", true);
  };

  const getSaveOptionsMenu = () => (
    <Menu
      onClick={({ key }) => {
        if (key === 'document') {
          void openDocumentSimilarityPreview();
          return;
        }

        if (key === 'type') {
          openTypePreview();
          return;
        }

        void handleSaveOptionSelect(key as string);
      }}
    >
      <Menu.Item key="section">Apply just for this section</Menu.Item>
      <Menu.Item key="type">Apply for all {htmlData.type} type within this document</Menu.Item>
      <Menu.Item key="document">Apply for similar sections within this document</Menu.Item>
    </Menu>
  );

  const submitFeedback = async () => {
    if (feedbackVisibleState === 'submitting' || feedbackVisibleState === 'previewing') {
      return;
    }

    const sectionDataId = htmlData.sectionDataId;
    const finalIssue = feedbackErrorType === OTHER_ISSUE_VALUE
      ? feedbackCustomIssue.trim()
      : feedbackErrorType.trim();

    if (!sectionDataId) {
      message.error('Missing section data id');
      return;
    }

    if (!finalIssue) {
      message.error('Please select an issue type');
      return;
    }

    if (feedbackErrorType === OTHER_ISSUE_VALUE && !feedbackCustomIssue.trim()) {
      message.error('Please enter a custom issue');
      return;
    }

    if (feedbackScore === null || !Number.isFinite(feedbackScore) || feedbackScore < 1 || feedbackScore > 5) {
      message.error('Please provide a score between 1 and 5');
      return;
    }

    try {
      setFeedbackVisibleState('submitting');
      const result = await submitReview({
        section_data_id: sectionDataId,
        review_text: feedbackText.trim() || 'No additional review text provided.',
        score: feedbackScore,
        date: new Date().toISOString(),
        issue: finalIssue,
      });

      message.success('Feedback submitted');
      setSubmittedReviewCounts(result.reviewCounts || []);
      setFeedbackVisibleState('previewing');
    } catch {
      setFeedbackVisibleState('input');
      message.error('Failed to submit feedback');
    }
  };

  const closeFeedbackPanel = () => {
    setFeedbackVisibleState('');
  };

  const renderedIssueOptions = Array.from(
    new Set([...feedbackIssueOptions, 'Other'])
  );

  const updateTypeLabel = (updateType: number) => {
    if (updateType === 1) return 'Prompt';
    if (updateType === 2) return 'Example';
    if (updateType === 3) return 'Prompt + Example';
    return `Type ${updateType}`;
  };

  const renderFeedbackSummary = () => {
    const maxTotal = Math.max(1, ...submittedReviewCounts.map((item) => item.totalReviews || 0));

    return (
      <div
        style={{
          borderRadius: 12,
          padding: 12,
          background: 'linear-gradient(180deg, #f6ffed 0%, #ffffff 100%)',
          border: '1px solid #b7eb8f',
          boxShadow: '0 6px 18px rgba(82, 196, 26, 0.12)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <CheckCircleTwoTone twoToneColor="#52c41a" style={{ fontSize: 24 }} />
          <div>
            <div style={{ fontWeight: 600 }}>Thanks for the feedback.</div>
            <div style={{ fontSize: 12, color: '#666' }}>
              Awesome work!
            </div>
          </div>
        </div>

        <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8, color: '#555' }}>
          Review Distribution by Update Type
        </div>

        {submittedReviewCounts.length === 0 && (
          <div style={{ fontSize: 12, color: '#666' }}>No summary data returned.</div>
        )}

        {submittedReviewCounts.map((item) => {
          const totalWidth = Math.max(6, Math.round((item.totalReviews / maxTotal) * 100));
          const multiWidth = item.totalReviews > 0
            ? Math.max(0, Math.round((item.isMultiSectionChange / item.totalReviews) * totalWidth))
            : 0;

          return (
            <div key={item.updateType} style={{ marginBottom: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
                <span>{updateTypeLabel(item.updateType)}</span>
                <span>
                  {item.totalReviews} total
                  {item.isMultiSectionChange > 0 ? ` • ${item.isMultiSectionChange} multi-section` : ''}
                </span>
              </div>
              <div style={{ height: 10, background: '#f0f0f0', borderRadius: 999, overflow: 'hidden' }}>
                <div
                  style={{
                    width: `${totalWidth}%`,
                    height: '100%',
                    background: 'linear-gradient(90deg, #69c0ff 0%, #1677ff 100%)',
                    position: 'relative',
                    transition: 'width 300ms ease',
                  }}
                >
                  {multiWidth > 0 && (
                    <div
                      style={{
                        width: `${multiWidth}%`,
                        height: '100%',
                        background: 'rgba(255,255,255,0.55)',
                        position: 'absolute',
                        right: 0,
                        top: 0,
                      }}
                      title="Multi-section change portion"
                    />
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <div
      ref={(el) => registerRef(htmlData.id, el)}
      className={`htmlDataSection ${htmlData.type}Section ${(isActive || feedbackVisibleState !== '') ? 'isActive ' : ''} ${edited ? 'isEditing ' : ''} ${isFocused ? 'isFocused ' : ''}`}
      onClick={() => {
        if (htmlData.id !== activeEditingDataId) {
          setTimeout(() => {
            dispatch({
              type: 'SET_ACTIVE_EDITING_DATA_ID',
              payload: htmlData.id,
            });
          }, 0);
        }
      }}
      style={{ paddingTop: (isFocused ? '45px' : '') }}
      onFocus={() => { setIsFocused(true); }}
      onBlur={() => setIsFocused(false)}
    >
      <div className={`htmlSectionButtons ${(isFocused || saveState.loading || feedbackVisibleState !== '') ? 'isActive' : ''}`}>
        {feedbackVisibleState === '' && (
          <div style={{ display: 'flex', width: '100%' }}>
            {((previousSaves as any)[htmlData.id] !== undefined && !saveState.loading) && (
              <Tooltip title={showDiff ? 'Hide diff' : 'Show diff'}>
                <Button
                  color="magenta"
                  size="small"
                  variant="filled"
                  style={{ margin: '0 6px' }}
                  icon={
                    showDiff
                      ? <EyeInvisibleOutlined />
                      : <EyeOutlined />
                  }
                  onClick={e => {
                    e.stopPropagation();
                    toggleDiff();
                  }}
                />
              </Tooltip>
            )}

            <Tooltip title={'Show history'}>
              <Button
                color="blue"
                size="small"
                variant="filled"
                style={{ margin: '0 6px' }}
                icon={<HistoryOutlined />}
                onClick={() => {
                  openHistory();
                }}
              />
            </Tooltip>

            <div style={{ flex: '1' }}>
              <TextArea
                rows={4}
                placeholder="Enter any instructions here for better results..."
                autoSize={{ minRows: 2, maxRows: 6 }}
                allowClear
                value={instructions}
                disabled={saveState.loading}
                onChange={(e) => {
                  setInstructions(e.target.value);
                }}
                onFocus={() => {
                  setEdited(true);
                }}
              />
            </div>

            {edited && (
              <Button
                color="danger"
                size="small"
                style={{ marginRight: '6px', marginLeft: '6px' }}
                variant="filled"
                disabled={saveState.loading}
                icon={<CloseOutlined />}
                onClick={(e) => {
                  e.stopPropagation();
                  onCancelLocal();
                }}
              />
            )}

            <Dropdown
              overlay={getSaveOptionsMenu()}
              trigger={['click']}
              visible={saveState.dropdownVisible}
              onVisibleChange={(visible) => {
                if (!visible) {
                  setSaveState({ loading: false, dropdownVisible: false });
                }
              }}
            >
              {(edited || instructions.length !== 0) && (
                <Button
                  color="cyan"
                  size="small"
                  variant="filled"
                  className='saveBtn'
                  disabled={saveState.loading}
                  icon={
                    saveState.loading ? (
                      <LoadingOutlined style={{ fontSize: 16 }} spin />
                    ) : (
                      <CheckOutlined />
                    )
                  }
                  onClick={(e) => {
                    e.stopPropagation();

                    if (e.shiftKey) {
                      void handleSaveOptionSelect('section', false);
                      return;
                    }

                    handleSave();
                  }}
                />
              )}
            </Dropdown>
          </div>
        )}

        {feedbackVisibleState !== '' && (
          <div style={{ display: 'flex', width: '100%', background: '#fff', padding: 12, borderRadius: 8, boxShadow: '0 2px 8px rgba(0,0,0,0.15)' }}>
            <div style={{ flex: '1' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
                <h3 style={{ margin: 0 }}>Feedback</h3>
                <Button
                  type="text"
                  size="small"
                  icon={<CloseOutlined />}
                  onClick={(e) => {
                    e.stopPropagation();
                    closeFeedbackPanel();
                  }}
                />
              </div>

              {feedbackVisibleState === 'previewing' ? (
                renderFeedbackSummary()
              ) : (
                <>
                  <div style={{ marginBottom: '10px', display: 'flex', flexDirection: 'row' }}>
                    <label htmlFor="errorType">Issue Type:</label>
                    <Select
                      id="errorType"
                      style={{ width: '100%', marginTop: 4 }}
                      value={feedbackErrorType || undefined}
                      placeholder="Select issue type"
                      allowClear
                      disabled={feedbackIssueOptionsLoading || feedbackVisibleState === 'submitting' || feedbackVisibleState === 'previewing'}
                      loading={feedbackIssueOptionsLoading}
                      onChange={(value) => {
                        const nextValue = value ?? '';
                        setFeedbackErrorType(nextValue);
                        if (nextValue !== OTHER_ISSUE_VALUE) {
                          setFeedbackCustomIssue('');
                        }
                      }}
                      options={renderedIssueOptions.map((issue) => ({
                        label: issue,
                        value: issue === 'Other' ? OTHER_ISSUE_VALUE : issue,
                      }))}
                    />
                  </div>

                  {feedbackErrorType === OTHER_ISSUE_VALUE && (
                    <div style={{ marginBottom: '10px', display: 'flex', flexDirection: 'row' }}>
                      <label htmlFor="customIssue">Custom Issue:</label>
                      <Input
                        id="customIssue"
                        value={feedbackCustomIssue}
                        disabled={feedbackVisibleState === 'submitting' || feedbackVisibleState === 'previewing'}
                        style={{ marginTop: 4 }}
                        onChange={(e) => setFeedbackCustomIssue(e.target.value)}
                        placeholder="Type the issue"
                      />
                    </div>
                  )}

                  <div style={{ marginBottom: '10px', display: 'flex', flexDirection: 'row' }}>
                    <label htmlFor="score">Score (1(Completely did not work) - 5(Worked completely)):</label>
                    <Select
                      id="score"
                      value={feedbackScore ?? undefined}
                      disabled={feedbackVisibleState === 'submitting' || feedbackVisibleState === 'previewing'}
                      style={{ width: '100%', marginTop: 4 }}
                      placeholder="Choose a score"
                      allowClear
                      onChange={(value) => setFeedbackScore(typeof value === 'number' ? value : null)}
                      options={[
                        { value: 1, label: '1 - Completely did not work' },
                        { value: 2, label: '2' },
                        { value: 3, label: '3' },
                        { value: 4, label: '4' },
                        { value: 5, label: '5 - Worked completely' },
                      ]}
                    />
                  </div>

                  <div style={{ marginBottom: '10px', display: 'flex', flexDirection: 'row' }}>
                    <label htmlFor="reviewText">Review Text (optional):</label>
                    <TextArea
                      id="reviewText"
                      rows={2}
                      value={feedbackText}
                      disabled={feedbackVisibleState === 'submitting' || feedbackVisibleState === 'previewing'}
                      style={{ marginTop: 4 }}
                      placeholder="Add any extra details (optional)"
                      onChange={(e) => setFeedbackText(e.target.value)}
                    />
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <Button
                      className='submitFeedbackBtn'
                      color="green"
                      size="small"
                      variant="filled"
                      loading={feedbackVisibleState === 'submitting'}
                      disabled={feedbackVisibleState === 'submitting'}
                      icon={feedbackVisibleState === 'previewing' ? <CheckOutlined /> : undefined}
                      onClick={() => {
                        submitFeedback();
                      }}
                    >
                      {feedbackVisibleState === 'submitting'
                        ? 'Submitting...'
                        : feedbackVisibleState === 'previewing'
                          ? 'Submitted'
                          : 'Submit Feedback'}
                    </Button>

                    {feedbackVisibleState === 'submitting' && (
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#666' }}>
                        <Spin size="small" />
                        Processing feedback...
                      </span>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        )}
      </div>

      <HistoryModal
        visible={historyVisible}
        onClose={closeHistory}
        onUse={handleUseHistory}
        sectionID={htmlData.id}
      />

      <VisualizationModal
        visible={visualizationVisible}
        onClose={closeVisualization}
        visLoadData={visLoadData}
      />

      <DocumentSimilarityModal
        open={similarityVisible}
        loading={similarityLoading}
        previewMode={similarityPreviewMode}
        sourceSectionId={htmlData.id}
        images={(state as any).images || []}
        similarityData={similarityData}
        similarityThreshold={similarityThreshold}
        selectedSectionIds={selectedSimilaritySectionIds}
        onCancel={closeSimilarityModal}
        onConfirm={confirmDocumentWideSave}
        onToggleSection={toggleSimilaritySectionSelection}
        onTogglePage={toggleSimilarityPageSelection}
        onThresholdChange={updateSimilarityThresholdSelection}
        onSectionClick={(sectionId) => {
          dispatch({
            type: 'SET_ACTIVE_EDITING_DATA_ID',
            payload: sectionId,
          });
        }}
      />

      {htmlData.type === "figure" && (
        <img
          style={{ maxWidth: '80vw', maxHeight: '80vh' }}
          src={`../media/sections/${htmlData.id}.png`}
          alt="Section"
        />
      )}

      <EditableDiv
        ref={editableRef}
        className={`editDiv ${(isFocused || feedbackVisibleState !== '') ? 'isActive' : ''}`}
        key={`${htmlData.id}-${resetCounter}`}
        initialContent={htmlData.data}
        onEdit={onEditLocal}
        showDiff={showDiff}
        generateVis={generateVis}
      />
    </div>
  );
};

export default HTMLDataViewerElem;
