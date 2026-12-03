export type AppId = 'darkarchive' | 'otakuai' | 'omniverse';

export interface Universe {
  key       : string;
  label     : string;
  emoji     : string;
  chips     : string[];
  agentChips: string[];
}

export interface Persona {
  appId            : AppId;
  displayName     ?: string;
  inputPlaceholder?: string;
  agentPlaceholder?: string;
  allUniversesLabel?: string;
  titleParts       : { pre: string; sep: string; main: string; badge: string };
  accentColor      : string;
  accentDim        : string;
  welcomeMessage   : string;
  hasUniverses     : boolean;
  defaultUniverse  : string | null;
  universes        : Universe[];
  avatarFallback   : string;
  darkOnly        ?: boolean;
}
