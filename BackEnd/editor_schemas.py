from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, JsonValue, EmailStr, model_validator, StrictStr, StrictInt, StrictFloat

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Role = Literal['editor', 'reader']
BlockType = Literal['text','heading','list','subpage','quote','divider','link','image','video','audio','code','file','bookmark']
ColumnType = Literal['text','number','date','select']

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')

class WorkspaceCreate(Input):
    name: Name
    description: str = Field(default='', max_length=10000)

class WorkspaceUpdate(Input):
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

class PageUpdate(Input):
    title: Name | None = None
    content: str | None = Field(default=None, max_length=1000000)

class PageMove(Input):
    parent_id: UUID | None

class BlockCreate(Input):
    type: BlockType
    content: dict[str, JsonValue] = Field(default_factory=dict)

class BlockUpdate(Input):
    content: dict[str, JsonValue]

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

class TableCreate(Input):
    name: Name
    columns: list[ColumnCreate] = Field(default_factory=list, max_length=100)
    row_count: int = Field(default=1, ge=0, le=200)

class Rename(Input):
    name: Name

class CellUpdate(Input):
    value: StrictStr | StrictInt | StrictFloat | None
