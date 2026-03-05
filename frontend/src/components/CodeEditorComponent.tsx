// CodeEditor.tsx
import React from 'react';
import MonacoEditor from '@monaco-editor/react';

interface CodeEditorComponentProps {
  value: any;
  language: 'xml' | 'md';
  readonly: boolean;
}

const CodeEditor: React.FC<CodeEditorComponentProps> = ({ value, language = "xml", readonly = false }) => {
    const monacoLanguage = language === 'md' ? 'markdown' : language;
  
    return (
      <MonacoEditor
        height="100vh"
        language={monacoLanguage}
        theme="vs-light"
        value={value}
        options={{
          minimap: { enabled: false },
          automaticLayout: true,
          readonly: readonly
        }}
      />
    );
};

export default CodeEditor;
