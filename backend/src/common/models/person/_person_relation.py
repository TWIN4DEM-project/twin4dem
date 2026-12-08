from django.db import models


class PersonField(models.OneToOneField):
    """Link a model to a person using a declared reverse relation name.

    A field declared on an abstract base is inherited with the same
    ``related_name``, causing naming collisions in the related ``Person`` model.
    This field reads the name of the related manager exposed by the ``Person``
    model from the ``person_related_name`` class attribute of the derived model.

    .. note::
        Django attaches a field to the abstract base and to each concrete
        child. The base has no ``person_related_name``, so the lookup falls
        back to the name given to the constructor. Concerning the derived class:
        plain class attributes are set before inherited fields are attached.

        In migrations, this field type shows up as a plain ``OneToOneField``
        with the resolved ``related_name``. The migration state has no
        ``person_related_name`` attribute, so it needs the explicit name, and
        it must not import this private module.
    """

    def contribute_to_class(self, cls, name, private_only=False):
        related_name = getattr(cls, "person_related_name", None)
        if related_name:
            self._related_name = self.remote_field.related_name = related_name
        super().contribute_to_class(cls, name, private_only)

    def deconstruct(self):
        name, _, args, kwargs = super().deconstruct()
        return name, "django.db.models.OneToOneField", args, kwargs


class PersonRelationModel(models.Model):
    """Base for records that exist at most once per person.

    Concrete children must set the ``person_related_name`` class attribute to
    the name of the reverse accessor on ``Person``.
    """

    person = PersonField("Person", on_delete=models.CASCADE)

    class Meta:
        abstract = True
