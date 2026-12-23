from typing import Annotated, Literal
import math
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, JsonValue, EmailStr, model_validator, field_validator, StrictBool, StrictStr, StrictInt, StrictFloat

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Role = Literal['editor', 'reader']
BlockType = Literal['text','heading','list','subpage','quote','divider','link','image','video','audio','code','file','bookmark']
ColumnType = Literal['text','number','date','select']

def validate_json(value):
    if isinstance(value, str):
        if '\x00' in value:
            raise ValueError('NUL characters are not supported')
        try:
            value.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise ValueError('Invalid Unicode string') from exc
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Non-finite numbers are not supported')
    elif isinstance(value, dict):
        for key, item in value.items():
            validate_json(key)
            validate_json(item)
    elif isinstance(value, list):
        for item in value:
            validate_json(item)


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)

    @model_validator(mode='before')
    @classmethod
    def validate_input(cls, value):
        validate_json(value)
        return value


class PatchInput(Input):
    @model_validator(mode='before')
    @classmethod
    def require_changes(cls, value):
        if isinstance(value, dict) and (not value or any(v is None for v in value.values())):
            raise ValueError('Provide at least one non-null field')
        return value

class WorkspaceCreate(Input):
    name: Name
    description: str = Field(default='', max_length=10000)

class WorkspaceUpdate(PatchInput):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=10000)

class Invite(Input):
    email: EmailStr
    role: Role

class RoleUpdate(Input):
    role: Role

class PageCreate(Input):
    title: Name
    parent_id: UUID | None = None
    content: str = Field(default='', max_length=1000000)

class PageUpdate(PatchInput):
    title: Name | None = None
    content: str | None = Field(default=None, max_length=1000000)

class PagePrivacy(Input):
    is_private: bool

class PageMove(Input):
    parent_id: UUID | None

Color = Annotated[str, StringConstraints(pattern=r'^#[0-9A-Fa-f]{6}$')]


class BlockStyle(Input):
    text_color: Color | None = None
    background_color: Color | None = None


class TableAppearance(Input):
    text_color: Color | None = None
    background_color: Color | None = None
    header_background_color: Color | None = None
    border_color: Color | None = None
    density: Literal['compact', 'normal', 'comfortable'] = 'normal'
    striped: StrictBool = False
    show_borders: StrictBool = True


def normalize_block_content(content):
    if 'style' in content:
        if not isinstance(content['style'], dict):
            raise ValueError('style must be an object')
        content = {**content, 'style': BlockStyle.model_validate(content['style']).model_dump(exclude_none=True)}
    return content


class BlockCreate(Input):
    type: BlockType
    content: dict[str, JsonValue] = Field(default_factory=dict)

    _style = field_validator("content")(normalize_block_content)

class BlockUpdate(PatchInput):
    content: dict[str, JsonValue] | None = None
    style: BlockStyle | None = None

    _style = field_validator("content")(normalize_block_content)


class DuplicatePage(Input):
    title: Name | None = None

class BlockOrder(Input):
    block_ids: list[UUID]

class ColumnCreate(Input):
    name: Name
    type: ColumnType = 'text'
    options: list[Name] = Field(default_factory=list, max_length=200)

    @model_validator(mode='after')
    def validate_options(self):
        if self.type == 'select' and (not self.options or len(set(self.options)) != len(self.options)):
            raise ValueError('Select requires unique nonempty options')
        if self.type != 'select' and self.options:
            raise ValueError('Options are only supported by select')
        return self

class ColumnUpdate(PatchInput):
    name: Name | None = None
    type: ColumnType | None = None
    options: list[Name] | None = Field(default=None, max_length=200)


class TableCreate(Input):
    name: Name
    columns: list[ColumnCreate] = Field(default_factory=list, max_length=100)
    row_count: StrictInt = Field(default=1, ge=0, le=200)
    appearance: TableAppearance | None = None


class TableUpdate(PatchInput):
    name: Name | None = None
    appearance: TableAppearance | None = None

class Rename(Input):
    name: Name

class CellUpdate(Input):
    value: StrictStr | StrictInt | StrictFloat | None
